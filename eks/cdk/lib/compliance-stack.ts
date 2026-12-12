import * as cdk from 'aws-cdk-lib';
import * as cw from 'aws-cdk-lib/aws-cloudwatch';
import * as cwActions from 'aws-cdk-lib/aws-cloudwatch-actions';
import * as config from 'aws-cdk-lib/aws-config';
import * as events from 'aws-cdk-lib/aws-events';
import * as targets from 'aws-cdk-lib/aws-events-targets';
import * as guardduty from 'aws-cdk-lib/aws-guardduty';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as sns from 'aws-cdk-lib/aws-sns';
import * as subs from 'aws-cdk-lib/aws-sns-subscriptions';
import { Construct } from 'constructs';
import { ClusterStack } from './cluster-stack';
import { EksWorkshopConfig } from './config';
import { FoundationStack } from './foundation-stack';

export interface ComplianceStackProps extends cdk.StackProps {
  readonly config: EksWorkshopConfig;
  readonly foundation: FoundationStack;
  readonly cluster: ClusterStack;
}

/** 감사 로그 탐지 규칙. Lab 03/11 이 이 이름을 그대로 쓴다 */
export interface AuditDetection {
  readonly name: string;
  readonly isms: string;
  readonly description: string;
  readonly pattern: string;
}

const done = '($.stage = "ResponseComplete")';
const any = (field: string, values: string[]) => '(' + values.map((v) => `(${field} = "${v}")`).join(' || ') + ')';
const WRITE = ['create', 'update', 'patch', 'delete'];

/**
 * 쿠버네티스 감사 로그(audit)에서 "사람이 컨테이너 안으로 들어가려는 시도"와 "통제 장치를 건드리는 시도"를 잡는다.
 * 거부된 시도(403)도 ResponseComplete 로 남으므로 "시도 횟수"를 센다. 성공 여부는 responseStatus.code 로 구분
 * (exec 성공은 101 Switching Protocols).
 */
export const AUDIT_DETECTIONS: AuditDetection[] = [
  {
    name: 'PodExec', isms: '2.5.6 / 2.9.4', description: 'kubectl exec (성공·거부 모두)',
    pattern: `{ ($.objectRef.subresource = "exec") && ${done} }`,
  },
  {
    name: 'PodAttachOrPortForward', isms: '2.5.6 / 2.6.7', description: 'kubectl attach / port-forward',
    pattern: `{ ${any('$.objectRef.subresource', ['attach', 'portforward'])} && ${done} }`,
  },
  {
    name: 'EphemeralContainer', isms: '2.5.6', description: 'kubectl debug (임시 컨테이너 주입)',
    pattern: `{ ($.objectRef.subresource = "ephemeralcontainers") && ${done} }`,
  },
  {
    name: 'NodesProxy', isms: '2.5.6 / 2.6.2', description: 'nodes/proxy 로 kubelet 직접 호출(exec 우회 경로)',
    pattern: `{ ($.objectRef.resource = "nodes") && ($.objectRef.subresource = "proxy") && ${done} }`,
  },
  {
    name: 'RbacChange', isms: '2.5.1 / 2.5.5', description: '권한(Role/Binding) 생성·변경·삭제',
    pattern: `{ ${any('$.objectRef.resource', ['roles', 'rolebindings', 'clusterroles', 'clusterrolebindings'])} && ${any('$.verb', WRITE)} && ${done} && ($.user.username != "system:*") && ($.user.username != "eks:*") }`,
  },
  {
    name: 'GuardrailChange', isms: '2.8.6 / 2.10.1', description: '승인 정책(ValidatingAdmissionPolicy)·네트워크 정책 변경',
    pattern: `{ ${any('$.objectRef.resource', ['validatingadmissionpolicies', 'validatingadmissionpolicybindings', 'validatingwebhookconfigurations', 'mutatingwebhookconfigurations', 'networkpolicies'])} && ${any('$.verb', WRITE)} && ${done} && ($.user.username != "system:*") && ($.user.username != "eks:*") }`,
  },
  {
    name: 'SecretReadByHuman', isms: '2.7.1 / 2.9.4', description: '사람(서비스 계정이 아닌 주체)의 Secret 조회',
    pattern: `{ ($.objectRef.resource = "secrets") && ${any('$.verb', ['get', 'list', 'watch'])} && ${done} && ($.user.username != "system:*") && ($.user.username != "eks:*") }`,
  },
  {
    // /livez·/readyz·/version 같은 상태 확인 주소는 원래 익명 허용이라 제외(objectRef 가 없는 요청).
    // kind 감사 로그로 시험해 보니 이걸 빼지 않으면 상태 확인만으로 1분에 수십 건씩 울렸다.
    // EKS 실측: 인증 없는 리소스 요청은 system:anonymous 가 아니라 "사용자 없음 + 401" 로, 그것도 인증 단계에서
    // 끊겨 ResponseStarted 단계로만 남는다(ResponseComplete 없음). kind 는 system:anonymous + 403. 둘 다 잡는다.
    name: 'AnonymousRequest', isms: '2.5.1 / 2.6.2', description: '인증 없이(또는 인증 실패로) 쿠버네티스 리소스에 접근',
    pattern: `{ (($.user.username = "system:anonymous") && ($.objectRef.resource = "*") && ${done}) || ($.responseStatus.code = 401) }`,
  },
];

/**
 * Lab 03/10/11 - 탐지와 증적
 *
 *  - 감사 로그 → 지표 필터 → 경보 → SNS(KMS)            : "누가 컨테이너에 들어갔나"를 실시간으로
 *  - CloudTrail(EKS API) → EventBridge → SNS             : 액세스 항목·클러스터 설정 변경, break-glass 역할 사용
 *  - GuardDuty EKS 발견사항 → EventBridge → SNS          : 위협 탐지
 *  - AWS Config 관리형 규칙                               : 비공개 주소, Secret 암호화, 로그, 지원 버전
 *
 * CloudTrail 추적과 Config 기록기는 계정에 이미 있는 것을 쓴다(만들지 않음). GuardDuty 도 기본은 만들지 않는다.
 */
export class ComplianceStack extends cdk.Stack {
  public readonly topic: sns.Topic;

  constructor(scope: Construct, id: string, props: ComplianceStackProps) {
    super(scope, id, props);
    const { config: cfg, foundation, cluster } = props;
    const p = cfg.prefix;

    this.topic = new sns.Topic(this, 'SecurityAlerts', {
      topicName: `${p}-security-alerts`,
      masterKey: foundation.key,
      enforceSSL: true,
    });
    if (cfg.alertEmail) this.topic.addSubscription(new subs.EmailSubscription(cfg.alertEmail));

    // ------------------------------------------------ 감사 로그 탐지
    const logGroup = logs.LogGroup.fromLogGroupName(this, 'ControlPlaneLogs', cluster.controlPlaneLogGroup.logGroupName);
    for (const d of AUDIT_DETECTIONS) {
      new logs.MetricFilter(this, `${d.name}Filter`, {
        logGroup,
        filterName: `${p}-${d.name}`,
        filterPattern: logs.FilterPattern.literal(d.pattern),
        metricNamespace: 'EksDd/Audit',
        metricName: d.name,
        metricValue: '1',
        // defaultValue: 0 을 두지 않는다. 로그가 늦게 오면 빈 시간이 0 으로 먼저 채워져 경보가 값을 놓친다(실배포에서 발견)
      });
      const alarm = new cw.Alarm(this, `${d.name}Alarm`, {
        alarmName: `${p}-audit-${d.name}`,
        alarmDescription: `[ISMS-P ${d.isms}] ${d.description}`,
        metric: new cw.Metric({ namespace: 'EksDd/Audit', metricName: d.name, statistic: 'Sum', period: cdk.Duration.minutes(1) }),
        threshold: 1,
        // 감사 로그는 CloudWatch 에 1~3분 늦게 도착한다. "최근 1분" 만 보면 늦게 온 값을 놓치므로
        // 최근 5분 중 1분이라도 1건 이상이면 경보(M of N). EKS 에서 실제로 1분 평가가 exec 4건을 놓쳤다.
        evaluationPeriods: 5,
        datapointsToAlarm: 1,
        comparisonOperator: cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
        treatMissingData: cw.TreatMissingData.NOT_BREACHING,
      });
      alarm.addAlarmAction(new cwActions.SnsAction(this.topic));
    }

    // ------------------------------------------------ EKS API 변경 (CloudTrail → EventBridge)
    new events.Rule(this, 'EksAccessChange', {
      ruleName: `${p}-eks-access-change`,
      description: 'EKS access entries / cluster config / pod identity changes',
      eventPattern: {
        source: ['aws.eks'],
        detailType: ['AWS API Call via CloudTrail'],
        detail: {
          eventName: [
            'CreateAccessEntry', 'UpdateAccessEntry', 'DeleteAccessEntry', 'AssociateAccessPolicy', 'DisassociateAccessPolicy',
            'UpdateClusterConfig', 'UpdateClusterVersion', 'AssociateIdentityProviderConfig', 'AssociateEncryptionConfig',
            'CreatePodIdentityAssociation', 'UpdatePodIdentityAssociation', 'DeletePodIdentityAssociation', 'DeleteCluster',
          ],
          requestParameters: { name: [cluster.clusterName] },
        },
      },
      targets: [new targets.SnsTopic(this.topic)],
    });
    // 일부 API 는 요청 본문에 name 대신 clusterName 을 쓴다
    new events.Rule(this, 'EksAccessChangeByClusterName', {
      ruleName: `${p}-eks-access-change-2`,
      eventPattern: {
        source: ['aws.eks'],
        detailType: ['AWS API Call via CloudTrail'],
        detail: { requestParameters: { clusterName: [cluster.clusterName] }, readOnly: [false] },
      },
      targets: [new targets.SnsTopic(this.topic)],
    });
    new events.Rule(this, 'BreakGlassAssumed', {
      ruleName: `${p}-breakglass-assumed`,
      description: 'Someone assumed the EKS break-glass role',
      eventPattern: {
        source: ['aws.sts'],
        detailType: ['AWS API Call via CloudTrail'],
        detail: {
          eventName: ['AssumeRole'],
          requestParameters: { roleArn: [`arn:${this.partition}:iam::${this.account}:role/${p}-breakglass`] },
        },
      },
      targets: [new targets.SnsTopic(this.topic)],
    });

    // ------------------------------------------------ GuardDuty
    new events.Rule(this, 'GuardDutyEksFindings', {
      ruleName: `${p}-guardduty-eks`,
      eventPattern: {
        source: ['aws.guardduty'],
        detailType: ['GuardDuty Finding'],
        detail: { resource: { resourceType: ['EKSCluster'] }, severity: [{ numeric: ['>=', 4] }] },
      },
      targets: [new targets.SnsTopic(this.topic)],
    });
    if (cfg.enableGuardDuty) {
      new guardduty.CfnDetector(this, 'Detector', {
        enable: true,
        features: [
          { name: 'EKS_AUDIT_LOGS', status: 'ENABLED' },
          { name: 'RUNTIME_MONITORING', status: 'ENABLED', additionalConfiguration: [{ name: 'EKS_ADDON_MANAGEMENT', status: 'ENABLED' }] },
        ],
      });
    }

    // ------------------------------------------------ AWS Config
    const ruleScope = config.RuleScope.fromResource(config.ResourceType.of('AWS::EKS::Cluster'));
    new config.ManagedRule(this, 'EndpointNoPublicAccess', {
      configRuleName: `${p}-eks-endpoint-no-public-access`,
      identifier: config.ManagedRuleIdentifiers.EKS_ENDPOINT_NO_PUBLIC_ACCESS,
      ruleScope,
      description: 'ISMS-P 2.6.1 - API server is reachable only from the VPC (publicAccessCidrs makes this NON_COMPLIANT on purpose)',
    });
    new config.ManagedRule(this, 'SecretsEncrypted', {
      configRuleName: `${p}-eks-secrets-encrypted`,
      identifier: config.ManagedRuleIdentifiers.EKS_SECRETS_ENCRYPTED,
      inputParameters: { kmsKeyArns: foundation.key.keyArn },
      ruleScope,
      description: 'ISMS-P 2.7.1 - Kubernetes secrets envelope-encrypted with the workshop CMK',
    });
    new config.ManagedRule(this, 'LoggingEnabled', {
      configRuleName: `${p}-eks-cluster-logging-enabled`,
      identifier: 'EKS_CLUSTER_LOGGING_ENABLED',
      ruleScope,
      description: 'ISMS-P 2.9.4 - all control plane log types enabled',
    });
    new config.ManagedRule(this, 'SupportedVersion', {
      configRuleName: `${p}-eks-cluster-supported-version`,
      identifier: config.ManagedRuleIdentifiers.EKS_CLUSTER_SUPPORTED_VERSION,
      inputParameters: { oldestVersionSupported: '1.35' },
      ruleScope,
      description: 'ISMS-P 2.10.8 - cluster version is not older than the agreed floor',
    });

    new cdk.CfnOutput(this, 'AlertTopicArn', { value: this.topic.topicArn });
  }
}

import * as cdk from 'aws-cdk-lib';
import * as cloudtrail from 'aws-cdk-lib/aws-cloudtrail';
import * as config from 'aws-cdk-lib/aws-config';
import * as events from 'aws-cdk-lib/aws-events';
import * as targets from 'aws-cdk-lib/aws-events-targets';
import * as guardduty from 'aws-cdk-lib/aws-guardduty';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as sns from 'aws-cdk-lib/aws-sns';
import * as subs from 'aws-cdk-lib/aws-sns-subscriptions';
import { Construct } from 'constructs';
import { WorkshopConfig } from './config';
import { FoundationStack } from './foundation-stack';
import { allowKey } from './util/kms';

export interface ComplianceStackProps extends cdk.StackProps {
  readonly config: WorkshopConfig;
  readonly foundation: FoundationStack;
}

/**
 * Lab 03 (로그인 차단의 "예방 + 탐지") / Lab 11 (ISMS-P 증적)
 *
 *  예방
 *   - ecsdd-deny-ecs-exec      : 사람 역할에 붙이는 Exec 금지 정책 (조직이면 SCP 로 - labs/03/policies)
 *   - ecsdd-breakglass-exec    : MFA + 태그된 태스크에만 Exec 가능한 비상 역할 (세션은 KMS 암호화 + 감사 로그)
 *  탐지
 *   - CloudTrail(로그 파일 무결성 검증) → S3 Object Lock          : 위·변조 방지 (2.9.4)
 *   - EventBridge: ExecuteCommand / Exec 활성화 / privileged 등록 → SNS  (2.6.2, 2.9.5)
 *   - AWS Config 관리형 규칙: ECS 태스크 정의/클러스터 설정 상시 점검 (2.10.1, 2.11.2)
 *   - GuardDuty Runtime Monitoring (ECS Fargate) (2.10.9)
 */
export class ComplianceStack extends cdk.Stack {
  public readonly alertTopic: sns.Topic;

  constructor(scope: Construct, id: string, props: ComplianceStackProps) {
    super(scope, id, props);
    const { config: c, foundation: f } = props;
    const p = c.prefix;

    // ------------------------------------------------------------ 알림
    this.alertTopic = new sns.Topic(this, 'SecurityAlerts', {
      topicName: `${p}-security-alerts`,
      masterKey: f.key,
      enforceSSL: true,
    });
    this.alertTopic.addToResourcePolicy(new iam.PolicyStatement({
      principals: [new iam.ServicePrincipal('events.amazonaws.com')],
      actions: ['sns:Publish'],
      resources: [this.alertTopic.topicArn],
    }));
    if (c.alertEmail) this.alertTopic.addSubscription(new subs.EmailSubscription(c.alertEmail));

    // ------------------------------------------------------------ 감사 로그 (위·변조 방지)
    const auditBucket = new s3.Bucket(this, 'AuditBucket', {
      // 이름을 고정하지 않음: RETAIN 버킷이 남아 있어도 재배포가 충돌하지 않도록
      versioned: true,
      objectLockEnabled: true,
      // 워크샵: GOVERNANCE + 1일 (s3:BypassGovernanceRetention 으로 정리 가능)
      // 운영  : COMPLIANCE + 접속기록 보존 기간 이상 (예: 1년, 고유식별·민감정보 처리 시 2년)
      objectLockDefaultRetention: s3.ObjectLockRetention.governance(cdk.Duration.days(c.auditRetentionDays)),
      encryption: s3.BucketEncryption.S3_MANAGED,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      enforceSSL: true,
      removalPolicy: cdk.RemovalPolicy.RETAIN,
    });

    const trailLogs = new logs.LogGroup(this, 'TrailLogs', {
      logGroupName: `/${p}/cloudtrail`,
      retention: logs.RetentionDays.ONE_YEAR,
      encryptionKey: f.key,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });
    new cloudtrail.Trail(this, 'Trail', {
      trailName: `${p}-audit-trail`,
      bucket: auditBucket,
      enableFileValidation: true, // 다이제스트 파일로 로그 위·변조 여부를 검증 (aws cloudtrail validate-logs)
      includeGlobalServiceEvents: true,
      isMultiRegionTrail: true,
      sendToCloudWatchLogs: true,
      cloudWatchLogGroup: trailLogs,
      managementEvents: cloudtrail.ReadWriteType.ALL,
    });

    // ------------------------------------------------------------ 탐지 규칙 (EventBridge)
    const alert = (id: string, title: string, pattern: events.EventPattern) => {
      new events.Rule(this, id, {
        ruleName: `${p}-${id.replace(/([a-z])([A-Z])/g, '$1-$2').toLowerCase()}`,
        description: title,
        eventPattern: pattern,
        targets: [new targets.SnsTopic(this.alertTopic, {
          message: events.RuleTargetInput.fromObject({
            alert: title,
            who: events.EventField.fromPath('$.detail.userIdentity.arn'),
            sourceIp: events.EventField.fromPath('$.detail.sourceIPAddress'),
            when: events.EventField.fromPath('$.time'),
            api: events.EventField.fromPath('$.detail.eventName'),
            error: events.EventField.fromPath('$.detail.errorCode'),
            request: events.EventField.fromPath('$.detail.requestParameters'),
          }),
        })],
      });
    };
    const ct = (eventName: string[], extra: Record<string, unknown> = {}): events.EventPattern => ({
      source: ['aws.ecs'],
      detailType: ['AWS API Call via CloudTrail'],
      detail: { eventSource: ['ecs.amazonaws.com'], eventName, ...extra },
    });

    // 성공/실패 모두 알림: 실패(AccessDenied)는 "누군가 시도했다"는 더 중요한 신호
    alert('ExecuteCommandAttempt', 'ECS Exec(컨테이너 접속) 시도 감지', ct(['ExecuteCommand']));
    alert('ExecEnabled', '서비스/태스크에 ECS Exec 활성화 시도', ct(['CreateService', 'UpdateService', 'RunTask', 'StartTask'],
      { requestParameters: { enableExecuteCommand: [true] } }));
    alert('PrivilegedTaskDef', 'privileged 컨테이너 태스크 정의 등록', ct(['RegisterTaskDefinition'],
      { requestParameters: { containerDefinitions: { privileged: [true] } } }));
    alert('RootTaskDef', 'readonlyRootFilesystem=false 태스크 정의 등록', ct(['RegisterTaskDefinition'],
      { requestParameters: { containerDefinitions: { readonlyRootFilesystem: [false] } } }));
    // RunTask 의 command override 는 "같은 태스크 역할로 임의 명령 실행" = 또 하나의 로그인 경로
    alert('RunTaskCommandOverride', 'RunTask 에 command override 사용 (임의 명령 실행 시도)', ct(['RunTask', 'StartTask'],
      { requestParameters: { overrides: { containerOverrides: { command: [{ exists: true }] } } } }));
    alert('SsmSessionToHost', '컨테이너 호스트/인스턴스로 SSM 세션 시작', {
      source: ['aws.ssm'],
      detailType: ['AWS API Call via CloudTrail'],
      detail: { eventSource: ['ssm.amazonaws.com'], eventName: ['StartSession'] },
    });
    alert('GuardDutyRuntime', 'GuardDuty 런타임 위협 탐지 (ECS)', {
      source: ['aws.guardduty'],
      detailType: ['GuardDuty Finding'],
      detail: { resource: { resourceType: ['ECSCluster'] }, severity: [{ numeric: ['>=', 4] }] },
    });

    // ------------------------------------------------------------ 예방: Exec 금지 / break-glass
    new iam.ManagedPolicy(this, 'DenyEcsExec', {
      managedPolicyName: `${p}-deny-ecs-exec`,
      description: 'Attach to human/CI roles: deny ECS Exec and enabling Exec',
      statements: [
        new iam.PolicyStatement({
          sid: 'DenyExecuteCommand',
          effect: iam.Effect.DENY,
          actions: ['ecs:ExecuteCommand'],
          resources: ['*'],
        }),
        new iam.PolicyStatement({
          sid: 'DenyEnablingExec',
          effect: iam.Effect.DENY,
          actions: ['ecs:CreateService', 'ecs:UpdateService', 'ecs:RunTask', 'ecs:StartTask'],
          resources: ['*'],
          conditions: { Bool: { 'ecs:enable-execute-command': 'true' } },
        }),
        new iam.PolicyStatement({
          sid: 'DenyDirectSsmSessionToEcsTasks',
          effect: iam.Effect.DENY,
          actions: ['ssm:StartSession'],
          resources: [`arn:${this.partition}:ecs:*:*:task/*`],
        }),
      ],
    });

    const breakGlass = new iam.Role(this, 'BreakGlassExec', {
      roleName: `${p}-breakglass-exec`,
      description: 'Break-glass only: MFA required, 1h session, Exec only into tasks tagged breakglass=allowed',
      assumedBy: new iam.AccountPrincipal(this.account).withConditions({
        Bool: { 'aws:MultiFactorAuthPresent': 'true' },
        NumericLessThan: { 'aws:MultiFactorAuthAge': '900' },
      }),
      maxSessionDuration: cdk.Duration.hours(1),
    });
    breakGlass.addToPolicy(new iam.PolicyStatement({
      actions: ['ecs:ExecuteCommand'],
      resources: [`arn:${this.partition}:ecs:${this.region}:${this.account}:task/${f.cluster.clusterName}/*`,
        f.cluster.clusterArn],
      conditions: { StringEquals: { 'aws:ResourceTag/breakglass': 'allowed' } },
    }));
    breakGlass.addToPolicy(new iam.PolicyStatement({
      actions: ['ecs:DescribeTasks', 'ecs:ListTasks'],
      resources: ['*'],
    }));
    allowKey(breakGlass, f.key, 'kms:Decrypt', 'kms:GenerateDataKey'); // Exec 세션 데이터 채널 KMS 암호화

    // ------------------------------------------------------------ AWS Config (상시 점검)
    let recorderReady: cdk.CfnResource | undefined;
    if (c.createConfigRecorder) {
      const configBucket = new s3.Bucket(this, 'ConfigBucket', {
        encryption: s3.BucketEncryption.S3_MANAGED,
        blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
        enforceSSL: true,
        removalPolicy: cdk.RemovalPolicy.DESTROY,
        autoDeleteObjects: true,
      });
      const role = new iam.Role(this, 'ConfigRole', {
        assumedBy: new iam.ServicePrincipal('config.amazonaws.com'),
        managedPolicies: [iam.ManagedPolicy.fromAwsManagedPolicyName('service-role/AWS_ConfigRole')],
      });
      configBucket.grantReadWrite(role);
      const recorder = new config.CfnConfigurationRecorder(this, 'Recorder', {
        name: `${p}-recorder`,
        roleArn: role.roleArn,
        // 비용을 줄이기 위해 워크샵에 필요한 리소스 타입만 기록
        recordingGroup: {
          allSupported: false,
          resourceTypes: [
            'AWS::ECS::TaskDefinition', 'AWS::ECS::Service', 'AWS::ECS::Cluster',
            'AWS::ECR::Repository', 'AWS::EC2::SecurityGroup', 'AWS::IAM::Role',
          ],
        },
      });
      const channel = new config.CfnDeliveryChannel(this, 'Delivery', {
        name: `${p}-delivery`,
        s3BucketName: configBucket.bucketName,
      });
      channel.addDependency(recorder);
      recorderReady = channel;
    }

    if (c.createConfigRecorder || this.node.tryGetContext('configRecorderExists') === true || this.node.tryGetContext('configRecorderExists') === 'true') {
      const rules: Record<string, string> = {
        EcsContainersNonPrivileged: 'ECS_CONTAINERS_NONPRIVILEGED',
        EcsContainersReadonly: 'ECS_CONTAINERS_READONLY_ACCESS',
        EcsNoEnvSecrets: 'ECS_NO_ENVIRONMENT_SECRETS',
        EcsLogConfiguration: 'ECS_TASK_DEFINITION_LOG_CONFIGURATION',
        EcsMemoryHardLimit: 'ECS_TASK_DEFINITION_MEMORY_HARD_LIMIT',
        EcsPidModeCheck: 'ECS_TASK_DEFINITION_PID_MODE_CHECK',
        EcsAwsvpc: 'ECS_AWSVPC_NETWORKING_ENABLED',
        EcsFargateLatestPlatform: 'ECS_FARGATE_LATEST_PLATFORM_VERSION',
        EcsContainerInsights: 'ECS_CONTAINER_INSIGHTS_ENABLED',
        EcsHostModeUser: 'ECS_TASK_DEFINITION_USER_FOR_HOST_MODE_CHECK',
        EcrPrivateImmutable: 'ECR_PRIVATE_TAG_IMMUTABILITY_ENABLED',
        EcrPrivateScan: 'ECR_PRIVATE_IMAGE_SCANNING_ENABLED',
        EcrLifecycle: 'ECR_PRIVATE_LIFECYCLE_POLICY_CONFIGURED',
      };
      // 일부 관리형 규칙은 필수 파라미터가 있습니다
      const ruleParams: Record<string, Record<string, string>> = {
        ECS_NO_ENVIRONMENT_SECRETS: { secretKeys: 'PASSWORD,PASSWD,SECRET,TOKEN,API_KEY,ACCESS_KEY,PRIVATE_KEY,CREDENTIAL' },
      };
      for (const [id, identifier] of Object.entries(rules)) {
        const rule = new config.ManagedRule(this, id, {
          configRuleName: `${p}-${identifier.toLowerCase().replace(/_/g, '-')}`,
          identifier,
          inputParameters: ruleParams[identifier],
        });
        if (recorderReady) rule.node.addDependency(recorderReady);
      }
    }

    // ------------------------------------------------------------ GuardDuty Runtime Monitoring
    if (c.enableGuardDuty) {
      new guardduty.CfnDetector(this, 'GuardDuty', {
        enable: true,
        features: [{
          name: 'RUNTIME_MONITORING',
          status: 'ENABLED',
          additionalConfiguration: [{ name: 'ECS_FARGATE_AGENT_MANAGEMENT', status: 'ENABLED' }],
        }],
      });
    }

    new cdk.CfnOutput(this, 'AuditBucketName', { value: auditBucket.bucketName });
    new cdk.CfnOutput(this, 'AlertTopicArn', { value: this.alertTopic.topicArn });
    new cdk.CfnOutput(this, 'BreakGlassRoleArn', { value: breakGlass.roleArn });
  }
}

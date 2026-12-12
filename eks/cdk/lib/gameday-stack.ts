import * as cdk from 'aws-cdk-lib';
import * as cw from 'aws-cdk-lib/aws-cloudwatch';
import * as eks from 'aws-cdk-lib/aws-eks';
import * as fis from 'aws-cdk-lib/aws-fis';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as logs from 'aws-cdk-lib/aws-logs';
import { Construct } from 'constructs';
import { APP_NAMESPACE, ClusterStack } from './cluster-stack';
import { EksWorkshopConfig } from './config';
import { FoundationStack } from './foundation-stack';

export interface GameDayStackProps extends cdk.StackProps {
  readonly config: EksWorkshopConfig;
  readonly foundation: FoundationStack;
  readonly cluster: ClusterStack;
}

/** FIS 가 쿠버네티스 안에서 쓰는 사용자 이름. k8s/gameday/fis-rbac.yaml 의 RoleBinding 과 같아야 한다 */
export const FIS_K8S_USER = 'fis-experiment';

/**
 * Lab 09 - 장애 주입 (ECS 워크샵의 GameDayStack 대응)
 *
 *  실험 1: api 파드 30% 삭제     → PDB/HPA/토폴로지 분산이 흡수하는지
 *  실험 2: backend 파드 50% 삭제 → Service 엔드포인트 갱신·재시도가 흡수하는지
 *  실험 3: 한 AZ 네트워크 차단   → 남은 AZ 로 버티는지, 존 이동(ARC zonal shift)으로 그 AZ 를 빼는 연습
 *
 *  ECS 와 다른 점
 *   - FIS 가 클러스터 "안"에 오케스트레이션 파드를 띄운다 → FIS 역할을 액세스 항목으로 등록하고 RBAC 를 줘야 한다.
 *   - 그 파드의 이미지는 기본값이 퍼블릭 레지스트리라서 NAT 없는 VPC 에서는 못 받는다 → ECR 로 복사해 fisPodImage 로 지정.
 *   - 그 파드도 PSA restricted 와 승인 정책을 통과해야 한다 → fisPodSecurityPolicy=restricted.
 *   - 네트워크 지연·CPU 부하 같은 파드 실험은 "임시 컨테이너(ephemeral container)"를 주입하는데,
 *     이 워크샵은 Lab 03 에서 임시 컨테이너를 승인 정책으로 막았다 → 일부러 삭제 실험만 둔다(보안 통제와 장애 실험의 충돌).
 *
 *  중지 조건: shop 네임스페이스 접근 로그의 5xx 가 1분에 50건 이상이면 즉시 중단
 */
export class GameDayStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props: GameDayStackProps) {
    super(scope, id, props);
    const { config: c, foundation: f, cluster: k } = props;
    const p = c.prefix;

    const logGroup = new logs.LogGroup(this, 'FisLogs', {
      logGroupName: `/${p}/fis`,
      retention: logs.RetentionDays.ONE_MONTH,
      encryptionKey: f.key,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    // 중지 조건용 지표: Fluent Bit 가 JSON 접근 로그를 log_processed 아래로 풀어 준다
    const appLogs = logs.LogGroup.fromLogGroupName(this, 'AppLogs', k.appLogGroupName);
    new logs.MetricFilter(this, 'Shop5xxFilter', {
      logGroup: appLogs,
      filterName: `${p}-shop-5xx`,
      filterPattern: logs.FilterPattern.literal(
        `{ ($.kubernetes.namespace_name = "${APP_NAMESPACE}") && ($.log_processed.msg = "access") && ($.log_processed.status >= 500) }`),
      metricNamespace: 'EksDd/App',
      metricName: 'Shop5xx',
      metricValue: '1',
      defaultValue: 0,
    });
    const stopAlarm = new cw.Alarm(this, 'Shop5xxAlarm', {
      alarmName: `${p}-shop-5xx`,
      metric: new cw.Metric({ namespace: 'EksDd/App', metricName: 'Shop5xx', statistic: 'Sum', period: cdk.Duration.minutes(1) }),
      threshold: 50,
      evaluationPeriods: 1,
      comparisonOperator: cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
      treatMissingData: cw.TreatMissingData.NOT_BREACHING,
    });

    const role = new iam.Role(this, 'FisRole', {
      assumedBy: new iam.ServicePrincipal('fis.amazonaws.com', {
        conditions: { StringEquals: { 'aws:SourceAccount': this.account } },
      }),
      managedPolicies: [iam.ManagedPolicy.fromAwsManagedPolicyName('service-role/AWSFaultInjectionSimulatorNetworkAccess')],
    });
    role.addToPolicy(new iam.PolicyStatement({ actions: ['eks:DescribeCluster'], resources: [k.cluster.attrArn] }));
    role.addToPolicy(new iam.PolicyStatement({
      actions: ['logs:CreateLogDelivery', 'logs:PutResourcePolicy', 'logs:DescribeResourcePolicies', 'logs:DescribeLogGroups'],
      resources: ['*'],
    }));
    // FIS 역할 → 쿠버네티스 사용자 fis-experiment. 권한은 k8s/gameday/fis-rbac.yaml (shop 네임스페이스 한정)
    new eks.CfnAccessEntry(this, 'FisEntry', {
      clusterName: k.clusterName, principalArn: role.roleArn, type: 'STANDARD', username: FIS_K8S_USER,
    });

    const common = {
      roleArn: role.roleArn,
      stopConditions: [{ source: 'aws:cloudwatch:alarm', value: stopAlarm.alarmArn }],
      logConfiguration: { logSchemaVersion: 2, cloudWatchLogsConfiguration: { LogGroupArn: logGroup.logGroupArn } },
      experimentOptions: { accountTargeting: 'single-account', emptyTargetResolutionMode: 'fail' },
    };
    const podDelete = (id: string, description: string, app: string, selection: string) =>
      new fis.CfnExperimentTemplate(this, id, {
        ...common,
        description,
        tags: { Name: `${p}-${id}` },
        targets: {
          pods: {
            resourceType: 'aws:eks:pod',
            selectionMode: selection,
            parameters: {
              clusterIdentifier: k.cluster.attrArn, namespace: APP_NAMESPACE,
              selectorType: 'labelSelector', selectorValue: `app=${app}`,
            },
          },
        },
        actions: {
          delete: {
            actionId: 'aws:eks:pod-delete',
            targets: { Pods: 'pods' },
            parameters: {
              kubernetesServiceAccount: FIS_K8S_USER,
              fisPodSecurityPolicy: 'restricted',
              ...(c.fisPodImage ? { fisPodContainerImage: c.fisPodImage } : {}),
            },
          },
        },
      });

    const e1 = podDelete('DeleteApi30', 'api 파드 30% 삭제', 'api', 'PERCENT(30)');
    const e2 = podDelete('DeleteBackend50', 'backend 파드 50% 삭제', 'backend', 'PERCENT(50)');

    // 첫 번째 AZ 의 사설 서브넷을 5분간 네트워크 차단(NACL 교체). 실제 AZ 장애와 비슷한 "회색 장애"
    const subnet = f.vpc.isolatedSubnets.concat(f.vpc.privateSubnets)[0];
    const e3 = new fis.CfnExperimentTemplate(this, 'AzNetworkDisrupt', {
      ...common,
      description: `${subnet.availabilityZone} 사설 서브넷 5분 차단`,
      tags: { Name: `${p}-AzNetworkDisrupt` },
      targets: {
        subnets: {
          resourceType: 'aws:ec2:subnet',
          selectionMode: 'ALL',
          resourceArns: [`arn:${this.partition}:ec2:${this.region}:${this.account}:subnet/${subnet.subnetId}`],
        },
      },
      actions: {
        disrupt: {
          actionId: 'aws:network:disrupt-connectivity',
          targets: { Subnets: 'subnets' },
          parameters: { duration: 'PT5M', scope: 'all' },
        },
      },
    });

    new cdk.CfnOutput(this, 'ExperimentDeleteApi30', { value: e1.attrId });
    new cdk.CfnOutput(this, 'ExperimentDeleteBackend50', { value: e2.attrId });
    new cdk.CfnOutput(this, 'ExperimentAzNetworkDisrupt', { value: e3.attrId });
    new cdk.CfnOutput(this, 'FisRoleArn', { value: role.roleArn });
  }
}

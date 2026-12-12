import * as cdk from 'aws-cdk-lib';
import * as eks from 'aws-cdk-lib/aws-eks';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as sm from 'aws-cdk-lib/aws-secretsmanager';
import { Construct } from 'constructs';
import { EksWorkshopConfig } from './config';
import { FoundationStack, retention } from './foundation-stack';

export interface ClusterStackProps extends cdk.StackProps {
  readonly config: EksWorkshopConfig;
  readonly foundation: FoundationStack;
}

/** 애플리케이션이 도는 네임스페이스. k8s/ 매니페스트와 같아야 한다 */
export const APP_NAMESPACE = 'shop';
/** 사람에게 주는 쿠버네티스 그룹. k8s/base/rbac.yaml 의 RoleBinding 과 이름이 같아야 한다 */
export const GROUP_DEPLOYERS = 'eksdd:deployers';
export const GROUP_BREAKGLASS = 'eksdd:breakglass';

/**
 * Lab 00/02/03 - EKS Auto Mode 클러스터
 *
 * ECS 와 다른 점(=EKS 에서 더 챙겨야 하는 것)
 *  1. 쿠버네티스 API 서버라는 "관리 화면"이 하나 더 생긴다 → 접근 경로(공개/비공개 주소), 인증(액세스 항목),
 *     권한(RBAC), 감사 로그(audit)를 전부 따로 설계해야 한다.
 *  2. 쿠버네티스 Secret 은 기본적으로 etcd 에 base64 로만 들어간다 → KMS 봉투 암호화를 켠다.
 *  3. 노드(EC2)가 내 계정에 생긴다 → Auto Mode 로 노드 OS 패치·교체를 AWS 에 맡기고(최대 21일 수명),
 *     노드에는 SSH/SSM 접속이 아예 없다(Bottlerocket 기반 불변 이미지).
 *
 * L2 `eks.Cluster` 대신 L1 `CfnCluster` 를 쓰는 이유: Auto Mode(computeConfig 등)를 직접 보여주고,
 * kubectl 람다(커스텀 리소스) 없이 순수 CloudFormation 으로만 만들기 위해서.
 * 쿠버네티스 안쪽 설정은 k8s/ 의 매니페스트로 따로 적용한다(GitOps 와 같은 흐름).
 */
export class ClusterStack extends cdk.Stack {
  public readonly cluster: eks.CfnCluster;
  public readonly clusterName: string;
  public readonly controlPlaneLogGroup: logs.LogGroup;
  public readonly nodeRole: iam.Role;
  /** Fluent Bit 이 컨테이너 표준 출력(접근 로그)을 보내는 로그 그룹 */
  public readonly appLogGroupName: string;

  constructor(scope: Construct, id: string, props: ClusterStackProps) {
    super(scope, id, props);
    const { config, foundation } = props;
    const p = config.prefix;
    this.clusterName = foundation.clusterName;

    // ----------------------------------------------------------- 로그 그룹
    // EKS 는 /aws/eks/<클러스터>/cluster 로그 그룹이 없으면 "암호화 없이, 영구 보관"으로 직접 만든다.
    // 미리 만들어 두면 KMS 암호화와 보관 기간(ISMS-P 2.9.4)을 코드로 강제할 수 있다.
    this.controlPlaneLogGroup = new logs.LogGroup(this, 'ControlPlaneLogs', {
      logGroupName: `/aws/eks/${this.clusterName}/cluster`,
      retention: retention(config.logRetentionDays),
      encryptionKey: foundation.key,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    // ----------------------------------------------------------- IAM 역할
    // Auto Mode 클러스터 역할: 노드·스토리지·로드밸런서·네트워크를 EKS 가 대신 관리하므로 정책이 4개 더 붙는다.
    const clusterRole = new iam.Role(this, 'ClusterRole', {
      assumedBy: new iam.SessionTagsPrincipal(new iam.ServicePrincipal('eks.amazonaws.com')),
      description: 'EKS Auto Mode cluster role',
      managedPolicies: [
        'AmazonEKSClusterPolicy', 'AmazonEKSComputePolicy', 'AmazonEKSBlockStoragePolicy',
        'AmazonEKSLoadBalancingPolicy', 'AmazonEKSNetworkingPolicy',
      ].map((n) => iam.ManagedPolicy.fromAwsManagedPolicyName(n)),
    });
    // 노드 역할: 최소 정책 2개뿐. 파드는 이 역할을 쓰지 못하게 IMDS 홉 제한(Auto Mode 기본값 1)으로 막혀 있다.
    // 이름을 고정하는 이유: k8s/ 의 NodeClass 매니페스트가 역할 "이름"으로 참조한다.
    this.nodeRole = new iam.Role(this, 'NodeRole', {
      roleName: `${p}-auto-node`,
      assumedBy: new iam.ServicePrincipal('ec2.amazonaws.com'),
      description: 'EKS Auto Mode node role (minimal)',
      managedPolicies: ['AmazonEKSWorkerNodeMinimalPolicy', 'AmazonEC2ContainerRegistryPullOnly']
        .map((n) => iam.ManagedPolicy.fromAwsManagedPolicyName(n)),
    });

    // ----------------------------------------------------------- 클러스터
    const subnets = foundation.vpc.isolatedSubnets.concat(foundation.vpc.privateSubnets).map((s) => s.subnetId);
    const publicAccess = config.publicAccessCidrs.length > 0;
    this.cluster = new eks.CfnCluster(this, 'Cluster', {
      name: this.clusterName,
      version: config.kubernetesVersion,
      roleArn: clusterRole.roleArn,
      // Auto Mode 는 CoreDNS/kube-proxy/VPC CNI 를 EKS 가 직접 관리하므로 자체 설치 애드온을 끈다(필수)
      bootstrapSelfManagedAddons: false,
      computeConfig: { enabled: true, nodePools: ['system', 'general-purpose'], nodeRoleArn: this.nodeRole.roleArn },
      kubernetesNetworkConfig: { elasticLoadBalancing: { enabled: true }, ipFamily: 'ipv4' },
      storageConfig: { blockStorage: { enabled: true } },
      resourcesVpcConfig: {
        subnetIds: subnets,
        endpointPrivateAccess: true,
        endpointPublicAccess: publicAccess,
        publicAccessCidrs: publicAccess ? config.publicAccessCidrs : undefined,
      },
      // 인증은 "액세스 항목(API)"만 쓴다. aws-auth ConfigMap 은 kubectl 로 누구나 고칠 수 있는 데다
      // 변경 이력이 CloudTrail 에 남지 않는다. 액세스 항목은 IAM API 라서 CloudTrail 에 남는다.
      // 클러스터를 만든 사람에게 자동으로 관리자를 주는 옵션도 끈다(숨은 관리자 방지).
      accessConfig: { authenticationMode: 'API', bootstrapClusterCreatorAdminPermissions: false },
      encryptionConfig: [{ provider: { keyArn: foundation.key.keyArn }, resources: ['secrets'] }],
      logging: {
        clusterLogging: {
          enabledTypes: ['api', 'audit', 'authenticator', 'controllerManager', 'scheduler'].map((type) => ({ type })),
        },
      },
      upgradePolicy: { supportType: 'STANDARD' },
      // 한 AZ 장애 때 ARC 존 이동으로 그 AZ 를 트래픽에서 뺄 수 있게 (Lab 09)
      zonalShiftConfig: { enabled: true },
      deletionProtection: false,
      tags: [{ key: 'Project', value: 'eks-deep-dive' }],
    });
    this.cluster.node.addDependency(this.controlPlaneLogGroup);
    // 클러스터 역할의 정책이 붙기 전에 클러스터 생성이 시작되면 Auto Mode 검증에서 실패할 수 있다
    this.cluster.node.addDependency(clusterRole);
    this.cluster.node.addDependency(this.nodeRole);
    // 봉투 암호화: 클러스터 역할이 키를 쓸 수 있어야 한다
    foundation.key.grant(clusterRole, 'kms:Encrypt', 'kms:Decrypt', 'kms:DescribeKey', 'kms:CreateGrant');

    // ----------------------------------------------------------- 액세스 항목 (누가 kubectl 을 쓰나)
    const clusterArn = this.cluster.attrArn;
    const policy = (name: string) => `arn:${this.partition}:eks::aws:cluster-access-policy/${name}`;
    const accountRoot = new iam.AccountRootPrincipal();
    const mfa = { Bool: { 'aws:MultiFactorAuthPresent': 'true' } };

    if (config.adminPrincipalArn) {
      new eks.CfnAccessEntry(this, 'AdminEntry', {
        clusterName: this.clusterName,
        principalArn: config.adminPrincipalArn,
        type: 'STANDARD',
        accessPolicies: [{ policyArn: policy('AmazonEKSClusterAdminPolicy'), accessScope: { type: 'cluster' } }],
      }).node.addDependency(this.cluster);
    }

    // 배포 담당: AWS 관리형 "Edit" 정책은 pods/exec 를 포함하므로 쓰지 않는다(Lab 03 함정).
    // 대신 쿠버네티스 그룹만 주고, 권한은 k8s/base/rbac.yaml 의 Role(exec 없음)로 정한다.
    const deployer = new iam.Role(this, 'DeployerRole', {
      roleName: `${p}-deployer`,
      assumedBy: accountRoot.withConditions(mfa),
      maxSessionDuration: cdk.Duration.hours(1),
      description: 'Deploys to the shop namespace. No exec/attach/port-forward.',
    });
    deployer.addToPolicy(new iam.PolicyStatement({ actions: ['eks:DescribeCluster'], resources: [clusterArn] }));
    new eks.CfnAccessEntry(this, 'DeployerEntry', {
      clusterName: this.clusterName, principalArn: deployer.roleArn, type: 'STANDARD',
      kubernetesGroups: [GROUP_DEPLOYERS],
    }).node.addDependency(this.cluster);

    // 감사 담당: 읽기 전용. AmazonEKSViewPolicy 는 Secret 을 읽지 못한다(AdminViewPolicy 는 읽을 수 있음 → 주지 않음)
    const auditor = new iam.Role(this, 'AuditorRole', {
      roleName: `${p}-auditor`,
      assumedBy: accountRoot.withConditions(mfa),
      maxSessionDuration: cdk.Duration.hours(1),
      description: 'Read-only cluster view for auditors (no secrets)',
    });
    auditor.addToPolicy(new iam.PolicyStatement({ actions: ['eks:DescribeCluster', 'eks:ListAccessEntries'], resources: [clusterArn] }));
    new eks.CfnAccessEntry(this, 'AuditorEntry', {
      clusterName: this.clusterName, principalArn: auditor.roleArn, type: 'STANDARD',
      accessPolicies: [{ policyArn: policy('AmazonEKSViewPolicy'), accessScope: { type: 'cluster' } }],
    }).node.addDependency(this.cluster);

    // 비상 접속(break-glass): 평소에는 아무도 exec 를 못 하고, 이 역할을 MFA 로 맡았을 때만 shop 네임스페이스에서 가능.
    // 이 역할을 맡는 것(AssumeRole) 자체가 CloudTrail 에 남고, exec 는 감사 로그에 남는다(Lab 03, 11).
    const breakGlass = new iam.Role(this, 'BreakGlassRole', {
      roleName: `${p}-breakglass`,
      assumedBy: accountRoot.withConditions(mfa),
      maxSessionDuration: cdk.Duration.hours(1),
      description: 'Emergency exec into shop namespace. Every use must have a ticket.',
    });
    breakGlass.addToPolicy(new iam.PolicyStatement({ actions: ['eks:DescribeCluster'], resources: [clusterArn] }));
    new eks.CfnAccessEntry(this, 'BreakGlassEntry', {
      clusterName: this.clusterName, principalArn: breakGlass.roleArn, type: 'STANDARD',
      kubernetesGroups: [GROUP_BREAKGLASS],
    }).node.addDependency(this.cluster);

    // ----------------------------------------------------------- Pod Identity (파드별 IAM 권한)
    // ECS 의 "태스크 역할"에 해당. 노드 역할을 파드가 같이 쓰지 않도록 서비스 계정마다 역할을 따로 준다.
    const demoSecret = new sm.Secret(this, 'ApiSecret', {
      secretName: `${p}/api/demo`,
      encryptionKey: foundation.key,
      generateSecretString: { passwordLength: 32, excludePunctuation: true },
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });
    const apiRole = new iam.Role(this, 'ApiPodRole', {
      assumedBy: new iam.SessionTagsPrincipal(new iam.ServicePrincipal('pods.eks.amazonaws.com')).withConditions({
        StringEquals: { 'aws:SourceAccount': this.account },
        ArnEquals: { 'aws:SourceArn': clusterArn },
      }),
      description: 'Pod Identity role for shop/api service account',
    });
    // Pod Identity 가 붙여 주는 세션 태그(kubernetes-namespace 등)로 한 번 더 좁힌다(ABAC)
    apiRole.addToPolicy(new iam.PolicyStatement({
      actions: ['secretsmanager:GetSecretValue'],
      resources: [demoSecret.secretArn],
      conditions: { StringEquals: { 'aws:PrincipalTag/kubernetes-namespace': APP_NAMESPACE } },
    }));
    foundation.key.grantDecrypt(apiRole);
    new eks.CfnPodIdentityAssociation(this, 'ApiPodIdentity', {
      clusterName: this.clusterName, namespace: APP_NAMESPACE, serviceAccount: 'api', roleArn: apiRole.roleArn,
    }).node.addDependency(this.cluster);

    // ----------------------------------------------------------- 애드온
    // HPA 가 CPU 사용량을 읽으려면 metrics-server 가 필요하다(Auto Mode 에 기본 포함되지 않음)
    new eks.CfnAddon(this, 'MetricsServer', {
      clusterName: this.clusterName, addonName: 'metrics-server', resolveConflicts: 'OVERWRITE',
    }).node.addDependency(this.cluster);

    // 컨테이너 로그 수집: ECS 는 awslogs 드라이버가 기본으로 있지만 EKS 는 로그 수집기를 따로 깔아야 한다.
    // CloudWatch Observability 애드온 = Container Insights + Fluent Bit. 로그 그룹을 미리 만들어 KMS·보관 기간을 강제한다.
    this.appLogGroupName = `/aws/containerinsights/${this.clusterName}/application`;
    for (const kind of ['application', 'dataplane', 'host', 'performance']) {
      new logs.LogGroup(this, `CiLogs-${kind}`, {
        logGroupName: `/aws/containerinsights/${this.clusterName}/${kind}`,
        retention: kind === 'application' ? retention(config.logRetentionDays) : logs.RetentionDays.ONE_MONTH,
        encryptionKey: foundation.key,
        removalPolicy: cdk.RemovalPolicy.DESTROY,
      });
    }
    const cwAgentRole = new iam.Role(this, 'CloudWatchAgentPodRole', {
      assumedBy: new iam.SessionTagsPrincipal(new iam.ServicePrincipal('pods.eks.amazonaws.com')).withConditions({
        StringEquals: { 'aws:SourceAccount': this.account },
      }),
      managedPolicies: [iam.ManagedPolicy.fromAwsManagedPolicyName('CloudWatchAgentServerPolicy')],
      description: 'Pod Identity role for amazon-cloudwatch-observability add-on',
    });
    const observability = new eks.CfnAddon(this, 'CloudWatchObservability', {
      clusterName: this.clusterName,
      addonName: 'amazon-cloudwatch-observability',
      resolveConflicts: 'OVERWRITE',
      podIdentityAssociations: [{ serviceAccount: 'cloudwatch-agent', roleArn: cwAgentRole.roleArn }],
      // 기본값은 Application Signals "자동 모니터": 모든 파드에 OpenTelemetry 계측 init 컨테이너를 몰래 끼워 넣는다.
      // 그 컨테이너가 PSA restricted(권한 상승·capability)를 어겨서 앱 파드가 전부 거부됐다(실배포에서 발견).
      // 남이 내 파드 스펙을 바꾸는 것 자체가 변경 통제(2.8.6) 관점에서 바람직하지 않으므로 끈다.
      configurationValues: JSON.stringify({ manager: { applicationSignals: { autoMonitor: { monitorAllServices: false } } } }),
    });
    observability.node.addDependency(this.cluster);
    observability.node.addDependency(...this.node.findAll().filter((c) => c instanceof logs.LogGroup));

    new cdk.CfnOutput(this, 'ClusterName', { value: this.clusterName });
    new cdk.CfnOutput(this, 'Kubeconfig', {
      value: `aws eks update-kubeconfig --name ${this.clusterName} --region ${this.region}`,
    });
    new cdk.CfnOutput(this, 'NodeRoleName', { value: this.nodeRole.roleName });
    new cdk.CfnOutput(this, 'DeployerRoleArn', { value: deployer.roleArn });
    new cdk.CfnOutput(this, 'AuditorRoleArn', { value: auditor.roleArn });
    new cdk.CfnOutput(this, 'BreakGlassRoleArn', { value: breakGlass.roleArn });
    new cdk.CfnOutput(this, 'ApiSecretName', { value: demoSecret.secretName });
  }
}

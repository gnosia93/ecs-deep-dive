import * as cdk from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import { loadConfig } from '../lib/config';
import { FoundationStack } from '../lib/foundation-stack';
import { ClusterStack } from '../lib/cluster-stack';
import { AUDIT_DETECTIONS, ComplianceStack } from '../lib/compliance-stack';
import { GameDayStack } from '../lib/gameday-stack';

const env = { account: '111111111111', region: 'ap-northeast-2' };

function build(context: Record<string, unknown> = {}) {
  const app = new cdk.App({ context: { prefix: 'eksdd', ...context } });
  const config = loadConfig(app.node);
  const foundation = new FoundationStack(app, 'EksDd-Foundation', { env, config });
  const cluster = new ClusterStack(app, 'EksDd-Cluster', { env, config, foundation });
  const compliance = new ComplianceStack(app, 'EksDd-Compliance', { env, config, foundation, cluster });
  const gameday = new GameDayStack(app, 'EksDd-GameDay', { env, config, foundation, cluster });
  return {
    f: Template.fromStack(foundation), c: Template.fromStack(cluster),
    k: Template.fromStack(compliance), g: Template.fromStack(gameday),
  };
}

const t = build();
const clusterProps = () => Object.values(t.c.findResources('AWS::EKS::Cluster'))[0].Properties;
const policyNames = (tpl: Template, logicalPrefix: string) => {
  const roles = tpl.findResources('AWS::IAM::Role');
  const key = Object.keys(roles).find((k) => k.startsWith(logicalPrefix))!;
  return JSON.stringify(roles[key].Properties.ManagedPolicyArns ?? []);
};

describe('Foundation (Lab 00)', () => {
  test('NAT 없음 + Auto Mode 가 쓰는 VPC 엔드포인트가 모두 있다', () => {
    t.f.resourceCountIs('AWS::EC2::NatGateway', 0);
    const services = JSON.stringify(Object.values(t.f.findResources('AWS::EC2::VPCEndpoint')).map((r) => r.Properties.ServiceName));
    for (const s of ['.eks', '.eks-auth', '.ec2', '.sts', '.ecr.api', '.ecr.dkr', '.elasticloadbalancing', '.logs', '.s3']) {
      expect(services).toContain(s);
    }
  });
  test('ALB 용 서브넷 태그가 있다 (없으면 Ingress 가 ALB 를 못 만든다)', () => {
    t.f.hasResourceProperties('AWS::EC2::Subnet', { Tags: Match.arrayWith([{ Key: 'kubernetes.io/role/elb', Value: '1' }]) });
    t.f.hasResourceProperties('AWS::EC2::Subnet', { Tags: Match.arrayWith([{ Key: 'kubernetes.io/role/internal-elb', Value: '1' }]) });
  });
  test('ECR: 태그 불변 + KMS + push 시 스캔', () => {
    t.f.hasResourceProperties('AWS::ECR::Repository', {
      ImageTagMutability: 'IMMUTABLE', ImageScanningConfiguration: { ScanOnPush: true },
      EncryptionConfiguration: { EncryptionType: 'KMS' },
    });
  });
});

describe('Cluster (Lab 00/02/03)', () => {
  test('Auto Mode: computeConfig/스토리지/로드밸런서 + 자체 애드온 끔', () => {
    const p = clusterProps();
    expect(p.ComputeConfig.Enabled).toBe(true);
    expect(p.StorageConfig.BlockStorage.Enabled).toBe(true);
    expect(p.KubernetesNetworkConfig.ElasticLoadBalancing.Enabled).toBe(true);
    expect(p.BootstrapSelfManagedAddons).toBe(false);
  });
  test('인증은 액세스 항목(API)만, 생성자 자동 관리자 없음', () => {
    expect(clusterProps().AccessConfig).toEqual({ AuthenticationMode: 'API', BootstrapClusterCreatorAdminPermissions: false });
  });
  test('Secret 은 고객 관리형 키로 봉투 암호화', () => {
    const enc = clusterProps().EncryptionConfig[0];
    expect(enc.Resources).toEqual(['secrets']);
    expect(JSON.stringify(enc.Provider.KeyArn)).toContain('WorkshopKey');
  });
  test('컨트롤 플레인 로그 5종 + 로그 그룹을 먼저 KMS/365일로 만든다', () => {
    const types = clusterProps().Logging.ClusterLogging.EnabledTypes.map((x: any) => x.Type).sort();
    expect(types).toEqual(['api', 'audit', 'authenticator', 'controllerManager', 'scheduler']);
    t.c.hasResourceProperties('AWS::Logs::LogGroup', {
      LogGroupName: '/aws/eks/eksdd-cluster/cluster', RetentionInDays: 365, KmsKeyId: Match.anyValue(),
    });
    const cluster = Object.values(t.c.findResources('AWS::EKS::Cluster'))[0];
    expect(JSON.stringify(cluster.DependsOn)).toContain('ControlPlaneLogs');
  });
  test('기본값: API 서버 공개 주소 꺼짐', () => {
    const v = clusterProps().ResourcesVpcConfig;
    expect(v.EndpointPublicAccess).toBe(false);
    expect(v.EndpointPrivateAccess).toBe(true);
  });
  test('publicAccessCidrs 를 주면 그 대역만 공개, 0.0.0.0/0 은 합성 단계에서 거부', () => {
    const v = Object.values(build({ publicAccessCidrs: '203.0.113.10/32' }).c.findResources('AWS::EKS::Cluster'))[0]
      .Properties.ResourcesVpcConfig;
    expect(v.EndpointPublicAccess).toBe(true);
    expect(v.PublicAccessCidrs).toEqual(['203.0.113.10/32']);
    expect(() => build({ publicAccessCidrs: '0.0.0.0/0' })).toThrow(/0\.0\.0\.0/);
  });
  test('액세스 항목에 exec 를 포함하는 Edit/Admin 계열 정책이나 Secret 을 읽는 AdminView 를 쓰지 않는다', () => {
    const entries = JSON.stringify(t.c.findResources('AWS::EKS::AccessEntry'));
    expect(entries).not.toMatch(/AmazonEKSEditPolicy|AmazonEKSAdminPolicy|AmazonEKSAdminViewPolicy|AmazonEKSClusterAdminPolicy/);
    t.c.hasResourceProperties('AWS::EKS::AccessEntry', { KubernetesGroups: ['eksdd:deployers'] });
    t.c.hasResourceProperties('AWS::EKS::AccessEntry', { KubernetesGroups: ['eksdd:breakglass'] });
  });
  test('adminPrincipalArn 을 줄 때만 관리자 항목이 생긴다', () => {
    const c = build({ adminPrincipalArn: 'arn:aws:iam::111111111111:role/Admin' }).c;
    const admin = Object.values(c.findResources('AWS::EKS::AccessEntry'))
      .find((r) => r.Properties.PrincipalArn === 'arn:aws:iam::111111111111:role/Admin');
    expect(JSON.stringify(admin!.Properties.AccessPolicies)).toContain('AmazonEKSClusterAdminPolicy');
    expect(Object.keys(t.c.findResources('AWS::EKS::AccessEntry')).some((k) => k.startsWith('AdminEntry'))).toBe(false);
  });
  test('사람용 역할(배포/감사/비상)은 MFA 필수, 세션 1시간', () => {
    for (const name of ['eksdd-deployer', 'eksdd-auditor', 'eksdd-breakglass']) {
      t.c.hasResourceProperties('AWS::IAM::Role', {
        RoleName: name, MaxSessionDuration: 3600,
        AssumeRolePolicyDocument: { Statement: [Match.objectLike({ Condition: { Bool: { 'aws:MultiFactorAuthPresent': 'true' } } })] },
      });
    }
  });
  test('Pod Identity: shop/api 전용 역할, 신뢰 정책은 이 클러스터로 한정', () => {
    t.c.hasResourceProperties('AWS::EKS::PodIdentityAssociation', { Namespace: 'shop', ServiceAccount: 'api' });
    const role = Object.entries(t.c.findResources('AWS::IAM::Role')).find(([k]) => k.startsWith('ApiPodRole'))![1];
    const st = role.Properties.AssumeRolePolicyDocument.Statement[0];
    expect(st.Action).toEqual(['sts:AssumeRole', 'sts:TagSession']);
    expect(st.Principal.Service).toBe('pods.eks.amazonaws.com');
    expect(st.Condition.ArnEquals['aws:SourceArn']).toBeDefined();
  });
  test('노드 역할은 최소 정책 2개뿐', () => {
    const p = policyNames(t.c, 'NodeRole');
    expect(p).toContain('AmazonEKSWorkerNodeMinimalPolicy');
    expect(p).toContain('AmazonEC2ContainerRegistryPullOnly');
    expect(JSON.parse(p)).toHaveLength(2);
  });
  test('컨테이너 로그 수집 애드온 + 로그 그룹을 먼저 KMS 로 만든다', () => {
    const addon = Object.values(t.c.findResources('AWS::EKS::Addon')).find((r) => r.Properties.AddonName === 'amazon-cloudwatch-observability')!;
    expect(addon.Properties.PodIdentityAssociations[0].ServiceAccount).toBe('cloudwatch-agent');
    // 자동 계측이 켜져 있으면 PSA restricted 네임스페이스의 파드가 전부 거부된다(실배포에서 발견)
    expect(JSON.parse(addon.Properties.ConfigurationValues).manager.applicationSignals.autoMonitor.monitorAllServices).toBe(false);
    expect(JSON.stringify(addon.DependsOn)).toContain('CiLogsapplication');
    t.c.hasResourceProperties('AWS::Logs::LogGroup', {
      LogGroupName: '/aws/containerinsights/eksdd-cluster/application', KmsKeyId: Match.anyValue(),
    });
  });
});

describe('Compliance (Lab 03/11)', () => {
  test('감사 로그 탐지 규칙마다 지표 필터 + SNS 경보', () => {
    t.k.resourceCountIs('AWS::Logs::MetricFilter', AUDIT_DETECTIONS.length);
    t.k.resourceCountIs('AWS::CloudWatch::Alarm', AUDIT_DETECTIONS.length);
    for (const name of ['PodExec', 'PodAttachOrPortForward', 'EphemeralContainer', 'NodesProxy']) {
      t.k.hasResourceProperties('AWS::Logs::MetricFilter', { MetricTransformations: [Match.objectLike({ MetricName: name })] });
    }
    const alarms = Object.values(t.k.findResources('AWS::CloudWatch::Alarm'));
    for (const a of alarms) {
      expect(a.Properties.AlarmActions).toHaveLength(1);
      // 늦게 도착하는 감사 로그를 놓치지 않도록 5분 중 1분 (실배포 회귀 방지)
      expect([a.Properties.EvaluationPeriods, a.Properties.DatapointsToAlarm]).toEqual([5, 1]);
    }
    for (const f of Object.values(t.k.findResources('AWS::Logs::MetricFilter'))) {
      expect(f.Properties.MetricTransformations[0].DefaultValue).toBeUndefined();
    }
  });
  test('알림 토픽은 KMS 암호화', () => {
    t.k.hasResourceProperties('AWS::SNS::Topic', { KmsMasterKeyId: Match.anyValue() });
  });
  test('break-glass 역할 사용과 액세스 항목 변경을 EventBridge 로 잡는다', () => {
    t.k.hasResourceProperties('AWS::Events::Rule', {
      EventPattern: Match.objectLike({ source: ['aws.sts'], detail: Match.objectLike({ eventName: ['AssumeRole'] }) }),
    });
    t.k.hasResourceProperties('AWS::Events::Rule', {
      EventPattern: Match.objectLike({ detail: Match.objectLike({ eventName: Match.arrayWith(['CreateAccessEntry', 'AssociateAccessPolicy']) }) }),
    });
  });
  test('Config 규칙 4종, GuardDuty detector 는 기본으로 만들지 않는다', () => {
    t.k.resourceCountIs('AWS::Config::ConfigRule', 4);
    t.k.resourceCountIs('AWS::Config::ConfigurationRecorder', 0);
    t.k.resourceCountIs('AWS::GuardDuty::Detector', 0);
    build({ enableGuardDuty: 'true' }).k.resourceCountIs('AWS::GuardDuty::Detector', 1);
  });
});

describe('GameDay (Lab 09)', () => {
  test('모든 실험에 중지 조건(5xx 경보)이 있다', () => {
    const tpls = Object.values(t.g.findResources('AWS::FIS::ExperimentTemplate'));
    expect(tpls).toHaveLength(3);
    for (const x of tpls) expect(x.Properties.StopConditions[0].Source).toBe('aws:cloudwatch:alarm');
  });
  test('파드 실험은 restricted 보안 수준으로만, 임시 컨테이너가 필요한 실험은 없다', () => {
    const actions = Object.values(t.g.findResources('AWS::FIS::ExperimentTemplate'))
      .flatMap((x) => Object.values(x.Properties.Actions) as any[]);
    for (const a of actions.filter((a) => a.ActionId.startsWith('aws:eks:'))) {
      expect(a.ActionId).toBe('aws:eks:pod-delete');
      expect(a.Parameters.fisPodSecurityPolicy).toBe('restricted');
    }
  });
  test('FIS 역할은 액세스 항목으로 fis-experiment 사용자에 연결(정책 없음 = RBAC 로만 권한)', () => {
    t.g.hasResourceProperties('AWS::EKS::AccessEntry', { Username: 'fis-experiment', AccessPolicies: Match.absent() });
  });
});

describe('설정 검증', () => {
  test('CloudWatch Logs 가 지원하지 않는 보관 일수는 합성 단계에서 거부', () => {
    expect(() => build({ logRetentionDays: 100 })).toThrow(/logRetentionDays=100/);
  });
});

import * as cdk from 'aws-cdk-lib';
import { Annotations, Match, Template } from 'aws-cdk-lib/assertions';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import { loadConfig } from '../lib/config';
import { FoundationStack } from '../lib/foundation-stack';
import { ServiceStack } from '../lib/service-stack';
import { ComplianceStack } from '../lib/compliance-stack';
import { SupplyChainStack } from '../lib/supply-chain-stack';
import { EcsSecurityGuard } from '../lib/aspects/ecs-security-guard';

const env = { account: '111111111111', region: 'ap-northeast-2' };
// PrefixList.fromLookup 이 네트워크 없이 동작하도록 컨텍스트를 미리 채움
const lookupCtx = {
  'availability-zones:account=111111111111:region=ap-northeast-2': ['ap-northeast-2a', 'ap-northeast-2b', 'ap-northeast-2c'],
  'cc-api-provider:account=111111111111:expectedMatchCount=exactly-one:propertiesToReturn.0=PrefixListId:propertyMatch.PrefixListName=com.amazonaws.ap-northeast-2.s3:region=ap-northeast-2:typeName=AWS$:$:EC2$:$:PrefixList': [{ PrefixListId: 'pl-78a54011', Identifier: 'pl-78a54011' }],
};

function build(ctx: Record<string, unknown> = {}) {
  const app = new cdk.App({ context: { ...lookupCtx, ...ctx } });
  const config = loadConfig(app.node);
  const foundation = new FoundationStack(app, 'F', { env, config });
  const service = new ServiceStack(app, 'S', { env, config, foundation });
  const compliance = new ComplianceStack(app, 'C', { env, config, foundation });
  const supply = new SupplyChainStack(app, 'SC', { env, config, foundation });
  return { app, foundation, service, compliance, supply };
}

describe('hardened task definition (Lab 02)', () => {
  const { service } = build();
  const t = Template.fromStack(service);

  test('app 컨테이너는 read-only / non-root / cap drop ALL / init / versionConsistency', () => {
    t.hasResourceProperties('AWS::ECS::TaskDefinition', {
      Family: 'ecsdd-api',
      RuntimePlatform: { CpuArchitecture: 'ARM64', OperatingSystemFamily: 'LINUX' },
      ContainerDefinitions: Match.arrayWith([Match.objectLike({
        Name: 'app',
        ReadonlyRootFilesystem: true,
        User: '65532:65532',
        Privileged: false,
        VersionConsistency: 'enabled',
        LinuxParameters: Match.objectLike({ InitProcessEnabled: true, Capabilities: { Drop: ['ALL'] } }),
        HealthCheck: Match.objectLike({ Command: ['CMD', '/app', '-healthcheck'] }), // CMD = exec 형식, 셸 불필요
        LogConfiguration: Match.objectLike({ Options: Match.objectLike({ mode: 'non-blocking' }) }),
      })]),
    });
  });

  test('서비스는 ECS Exec 비활성 + 퍼블릭 IP 없음', () => {
    t.allResourcesProperties('AWS::ECS::Service', {
      EnableExecuteCommand: false,
      NetworkConfiguration: { AwsvpcConfiguration: Match.objectLike({ AssignPublicIp: 'DISABLED' }) },
    });
  });

  test('실행 역할의 ECR pull 권한은 "*" 가 아니다', () => {
    const policies = t.findResources('AWS::IAM::Policy');
    for (const [, p] of Object.entries<any>(policies)) {
      for (const st of p.Properties.PolicyDocument.Statement) {
        const actions = ([] as string[]).concat(st.Action);
        if (actions.includes('ecr:BatchGetImage') && st.Effect === 'Allow') {
          expect(st.Resource).not.toEqual('*');
        }
      }
    }
  });

  test('태스크 역할은 ssmmessages 를 명시적으로 Deny (Exec 채널 차단)', () => {
    t.hasResourceProperties('AWS::IAM::Policy', {
      PolicyDocument: { Statement: Match.arrayWith([Match.objectLike({ Effect: 'Deny', Action: 'ssmmessages:*' })]) },
    });
  });

  test('기본 배포 전략은 BLUE_GREEN + 라이프사이클 훅 2개 + 알람 롤백', () => {
    t.hasResourceProperties('AWS::ECS::Service', {
      ServiceName: 'ecsdd-api',
      DeploymentConfiguration: Match.objectLike({
        Strategy: 'BLUE_GREEN',
        Alarms: Match.objectLike({ Enable: true, Rollback: true }),
        LifecycleHooks: Match.arrayWith([
          Match.objectLike({ LifecycleStages: ['POST_TEST_TRAFFIC_SHIFT'] }),
          Match.objectLike({ LifecycleStages: ['PRE_SCALE_UP'] }),
        ]),
      }),
    });
  });

  test('보안 가드 위반 없음', () => {
    Annotations.fromStack(service).hasNoError('*', Match.stringLikeRegexp('EcsSecurityGuard'));
  });
});

describe('deployment strategy context (Lab 07)', () => {
  test.each(['CANARY', 'LINEAR', 'ROLLING'])('%s', (strategy) => {
    const { service } = build({ deploymentStrategy: strategy });
    const t = Template.fromStack(service);
    t.hasResourceProperties('AWS::ECS::Service', {
      ServiceName: 'ecsdd-api',
      DeploymentConfiguration: Match.objectLike({ Strategy: strategy }),
    });
  });
});

describe('capacity (Lab 06)', () => {
  test('useSpot=true 이면 FARGATE base 2 + FARGATE_SPOT', () => {
    const { service } = build({ useSpot: true });
    Template.fromStack(service).hasResourceProperties('AWS::ECS::Service', {
      ServiceName: 'ecsdd-api',
      CapacityProviderStrategy: [
        { CapacityProvider: 'FARGATE', Base: 2, Weight: 1 },
        { CapacityProvider: 'FARGATE_SPOT', Weight: 3 },
      ],
    });
  });
});

describe('foundation (Lab 00)', () => {
  const { foundation } = build();
  const t = Template.fromStack(foundation);
  test('natGateways=0 → NAT 없음 (egress-less)', () => {
    t.resourceCountIs('AWS::EC2::NatGateway', 0);
  });
  test('ECR 은 IMMUTABLE + KMS', () => {
    t.hasResourceProperties('AWS::ECR::Repository', {
      ImageTagMutability: 'IMMUTABLE',
      EncryptionConfiguration: Match.objectLike({ EncryptionType: 'KMS' }),
    });
  });
  test('클러스터: enhanced Container Insights + Exec 감사 로깅 OVERRIDE + Fargate 스토리지 CMK', () => {
    t.hasResourceProperties('AWS::ECS::Cluster', {
      ClusterSettings: [{ Name: 'containerInsights', Value: 'enhanced' }],
      Configuration: Match.objectLike({
        ExecuteCommandConfiguration: Match.objectLike({ Logging: 'OVERRIDE' }),
        ManagedStorageConfiguration: Match.objectLike({ FargateEphemeralStorageKmsKeyId: Match.anyValue() }),
      }),
    });
  });
});

describe('compliance (Lab 03 / 11)', () => {
  const { compliance } = build();
  const t = Template.fromStack(compliance);
  test('Exec 금지 정책에 ecs:enable-execute-command 조건 포함', () => {
    t.hasResourceProperties('AWS::IAM::ManagedPolicy', {
      PolicyDocument: { Statement: Match.arrayWith([Match.objectLike({
        Effect: 'Deny', Condition: { Bool: { 'ecs:enable-execute-command': 'true' } },
      })]) },
    });
  });
  test('CloudTrail 로그 무결성 검증 + Object Lock 버킷', () => {
    t.hasResourceProperties('AWS::CloudTrail::Trail', { EnableLogFileValidation: true });
    t.hasResourceProperties('AWS::S3::Bucket', { ObjectLockEnabled: true });
  });
  test('ExecuteCommand 탐지 규칙', () => {
    t.hasResourceProperties('AWS::Events::Rule', {
      EventPattern: Match.objectLike({ detail: Match.objectLike({ eventName: ['ExecuteCommand'] }) }),
    });
  });
});

describe('supply chain (Lab 04)', () => {
  const { supply } = build();
  test('pull through cache 는 ingest/ 접두사', () => {
    Template.fromStack(supply).hasResourceProperties('AWS::ECR::PullThroughCacheRule', {
      EcrRepositoryPrefix: 'ingest', UpstreamRegistryUrl: 'public.ecr.aws',
    });
  });
});

describe('EcsSecurityGuard (Lab 02 policy-as-code)', () => {
  function badStack(mode: 'error' | 'warn') {
    const app = new cdk.App();
    const stack = new cdk.Stack(app, 'Bad', { env });
    const vpc = new ec2.Vpc(stack, 'Vpc', { natGateways: 0 });
    const cluster = new ecs.Cluster(stack, 'C', { vpc });
    const td = new ecs.FargateTaskDefinition(stack, 'Td');
    td.addContainer('web', {
      image: ecs.ContainerImage.fromRegistry('nginx:latest'),
      environment: { DB_PASSWORD: 'x' },
    });
    new ecs.FargateService(stack, 'Svc', { cluster, taskDefinition: td, enableExecuteCommand: true, assignPublicIp: true });
    cdk.Aspects.of(stack).add(new EcsSecurityGuard(mode));
    return stack;
  }

  test('error 모드: 모든 위반이 합성 에러로', () => {
    const a = Annotations.fromStack(badStack('error'));
    for (const rule of ['READONLY_ROOT', 'NON_ROOT_USER', 'DROP_ALL_CAPS', 'NO_PLAINTEXT_SECRET_ENV', 'LOGGING_REQUIRED', 'NO_LATEST_TAG', 'NO_EXEC', 'NO_PUBLIC_IP']) {
      a.hasError('*', Match.stringLikeRegexp(`EcsSecurityGuard:${rule}`));
    }
  });

  test('예외는 사유와 함께 등록하면 해당 규칙만 면제', () => {
    const app = new cdk.App();
    const stack = new cdk.Stack(app, 'Ex', { env });
    const td = new ecs.FargateTaskDefinition(stack, 'Td');
    const c = td.addContainer('sidecar', {
      image: ecs.ContainerImage.fromRegistry('public.ecr.aws/x/y:1.0'),
      user: '1000', readonlyRootFilesystem: false,
      logging: ecs.LogDrivers.awsLogs({ streamPrefix: 's' }),
      linuxParameters: new ecs.LinuxParameters(stack, 'L'),
    });
    c.linuxParameters?.dropCapabilities(ecs.Capability.ALL);
    EcsSecurityGuard.exempt(td, 'sidecar', ['READONLY_ROOT'], 'fluent-bit 가 버퍼 파일을 루트에 씀 (벤더 이미지)');
    cdk.Aspects.of(stack).add(new EcsSecurityGuard('error'));
    Annotations.fromStack(stack).hasNoError('*', Match.stringLikeRegexp('EcsSecurityGuard'));
  });
});

describe('배포 시점에만 드러나는 오류를 합성 시점에 잡기 (실제로 겪은 것들)', () => {
  const { foundation, service, compliance, supply } = build();
  const stacks = [foundation, service, compliance, supply];
  // EC2 SG 규칙 설명 허용 문자: a-zA-Z0-9. _-:/()#,@[]+=&;{}!$*  ('->' 나 한글은 배포 시 실패)
  const SG_DESC = /^[a-zA-Z0-9. _\-:/()#,@[\]+=&;{}!$*]*$/;
  test('보안 그룹/규칙 설명은 EC2 허용 문자만', () => {
    for (const s of stacks) {
      const t = Template.fromStack(s).toJSON();
      for (const [id, r] of Object.entries<any>(t.Resources)) {
        const descs: string[] = [];
        if (r.Type === 'AWS::EC2::SecurityGroup') {
          descs.push(r.Properties.GroupDescription);
          for (const k of ['SecurityGroupIngress', 'SecurityGroupEgress']) for (const rule of r.Properties[k] ?? []) if (rule.Description) descs.push(rule.Description);
        }
        if (['AWS::EC2::SecurityGroupIngress', 'AWS::EC2::SecurityGroupEgress'].includes(r.Type) && r.Properties.Description) descs.push(r.Properties.Description);
        for (const d of descs) if (typeof d === 'string') expect({ id, d, ok: SG_DESC.test(d) }).toEqual({ id, d, ok: true });
      }
    }
  });
  test('IAM 역할/정책 설명은 Latin-1 범위 (한글 불가)', () => {
    for (const s of stacks) {
      const t = Template.fromStack(s).toJSON();
      for (const [id, r] of Object.entries<any>(t.Resources)) {
        if (['AWS::IAM::Role', 'AWS::IAM::ManagedPolicy'].includes(r.Type) && typeof r.Properties.Description === 'string') {
          expect({ id, ok: /^[\u0009\u000A\u000D -~¡-ÿ]*$/.test(r.Properties.Description) }).toEqual({ id, ok: true });
        }
      }
    }
  });
  test('metric math 에 MAX([..]) 같은 배열 함수 미사용 (타깃 추적 정책은 스칼라 연산만)', () => {
    const t = Template.fromStack(service).toJSON();
    for (const r of Object.values<any>(t.Resources)) {
      if (r.Type !== 'AWS::ApplicationAutoScaling::ScalingPolicy') continue;
      for (const m of r.Properties.TargetTrackingScalingPolicyConfiguration?.CustomizedMetricSpecification?.Metrics ?? []) {
        if (m.Expression) expect(m.Expression).not.toMatch(/\[/);
      }
    }
  });
  test('서비스는 실행 역할의 DefaultPolicy 생성 후에 만들어진다 (첫 태스크 AccessDenied 경합 방지)', () => {
    const t = Template.fromStack(service).toJSON();
    for (const [id, r] of Object.entries<any>(t.Resources)) {
      if (r.Type !== 'AWS::ECS::Service') continue;
      const deps: string[] = r.DependsOn ?? [];
      expect({ id, ok: deps.some((d) => /ExecutionRoleDefaultPolicy/.test(d)) }).toEqual({ id, ok: true });
    }
  });
  test('api 서비스는 훅 호출 역할의 정책 생성 후에 만들어진다 (첫 훅 호출 거부 경합 방지)', () => {
    const t = Template.fromStack(service).toJSON();
    const hookPolicies = Object.entries<any>(t.Resources)
      .filter(([id, r]) => r.Type === 'AWS::IAM::Policy' && /(ImageGate|SmokeTest)InvokeRole/.test(id)).map(([id]) => id);
    expect(hookPolicies.length).toBe(2);
    const api = Object.entries<any>(t.Resources).find(([id, r]) => r.Type === 'AWS::ECS::Service' && id.startsWith('ApiService'))!;
    for (const p of hookPolicies) expect(api[1].DependsOn).toContain(p);
  });
});

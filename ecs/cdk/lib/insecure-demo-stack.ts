import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as logs from 'aws-cdk-lib/aws-logs';
import { Construct } from 'constructs';
import { WorkshopConfig } from './config';
import { EcsSecurityGuard } from './aspects/ecs-security-guard';
import { FoundationStack } from './foundation-stack';
import { allowKey } from './util/kms';

export interface InsecureDemoStackProps extends cdk.StackProps {
  readonly config: WorkshopConfig;
  readonly foundation: FoundationStack;
}

/**
 * Lab 03 전용: "흔히 보는" 설정으로 띄운 서비스. 절대 운영에 쓰지 마세요.
 *
 *  - 셸/curl 이 있는 풀 이미지 (Dockerfile.bad), root 실행, 쓰기 가능한 루트 파일시스템
 *  - enableExecuteCommand=true + 태스크 역할에 ssmmessages 허용
 *  - 태스크 역할에 과도한 권한(ReadOnlyAccess) → 자격 증명 탈취 시 피해 반경을 체감
 *
 * EcsSecurityGuard 를 warn 모드로 붙여 "무엇이 위반인지" 합성 결과에서 그대로 보이게 합니다.
 */
export class InsecureDemoStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props: InsecureDemoStackProps) {
    super(scope, id, props);
    const { config: c, foundation: f } = props;
    const p = c.prefix;

    const taskRole = new iam.Role(this, 'OverPrivilegedTaskRole', {
      assumedBy: new iam.ServicePrincipal('ecs-tasks.amazonaws.com'),
      managedPolicies: [iam.ManagedPolicy.fromAwsManagedPolicyName('ReadOnlyAccess')],
    });
    // ECS Exec 에 필요한 채널 권한
    taskRole.addToPolicy(new iam.PolicyStatement({
      actions: ['ssmmessages:CreateControlChannel', 'ssmmessages:CreateDataChannel', 'ssmmessages:OpenControlChannel', 'ssmmessages:OpenDataChannel'],
      resources: ['*'],
    }));
    allowKey(taskRole, f.key, 'kms:Decrypt', 'kms:GenerateDataKey');
    f.execAuditLogGroup.grantWrite(taskRole);
    taskRole.addToPolicy(new iam.PolicyStatement({ actions: ['logs:DescribeLogGroups'], resources: ['*'] }));

    const td = new ecs.FargateTaskDefinition(this, 'TaskDef', {
      family: `${p}-insecure`,
      cpu: 256,
      memoryLimitMiB: 512,
      runtimePlatform: { cpuArchitecture: ecs.CpuArchitecture.ARM64, operatingSystemFamily: ecs.OperatingSystemFamily.LINUX },
      taskRole,
    });
    td.addContainer('app', {
      containerName: 'app',
      image: ecs.ContainerImage.fromEcrRepository(f.appRepo, String(this.node.tryGetContext('insecureTag') ?? 'insecure')),
      portMappings: [{ containerPort: 8080 }],
      environment: {
        ROLE: 'insecure-demo',
        SERVICE_NAME: `${p}-insecure`,
        DB_PASSWORD: 'P@ssw0rd-in-plaintext', // 일부러 넣은 나쁜 예 (가드가 경고)
      },
      logging: ecs.LogDrivers.awsLogs({
        streamPrefix: 'insecure',
        logGroup: new logs.LogGroup(this, 'Logs', { retention: logs.RetentionDays.ONE_WEEK, removalPolicy: cdk.RemovalPolicy.DESTROY }),
      }),
    });

    const sg = new ec2.SecurityGroup(this, 'Sg', { vpc: f.vpc, allowAllOutbound: true, description: 'insecure demo' });
    new ecs.FargateService(this, 'Service', {
      serviceName: `${p}-insecure`,
      cluster: f.cluster,
      taskDefinition: td,
      desiredCount: 1,
      minHealthyPercent: 0,
      enableExecuteCommand: true,
      vpcSubnets: { subnetGroupName: 'app' },
      securityGroups: [sg],
    });

    cdk.Aspects.of(this).add(new EcsSecurityGuard('warn'));
  }
}

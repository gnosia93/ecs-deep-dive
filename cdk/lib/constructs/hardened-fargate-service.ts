import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecr from 'aws-cdk-lib/aws-ecr';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as kms from 'aws-cdk-lib/aws-kms';
import * as logs from 'aws-cdk-lib/aws-logs';
import { Construct } from 'constructs';
import { allowKey } from '../util/kms';

export interface HardenedFargateServiceProps {
  readonly serviceName: string;
  readonly cluster: ecs.ICluster;
  readonly vpc: ec2.IVpc;
  readonly repository: ecr.IRepository;
  readonly imageTag: string;
  readonly key: kms.IKey;
  readonly cpu?: number;
  readonly memoryMiB?: number;
  readonly desiredCount: number;
  readonly environment?: Record<string, string>;
  readonly secrets?: Record<string, ecs.Secret>;
  /** Service Connect 로 다른 서비스에 노출할 이름 (예: backend) */
  readonly serviceConnectName?: string;
  readonly serviceConnectTls?: ecs.ServiceConnectTlsConfiguration;
  readonly capacityProviderStrategies?: ecs.CapacityProviderStrategy[];
  readonly deploymentStrategy?: ecs.DeploymentStrategy;
  readonly canaryConfiguration?: ecs.TrafficShiftConfig;
  readonly linearConfiguration?: ecs.TrafficShiftConfig;
  readonly bakeTime?: cdk.Duration;
  readonly healthCheckGracePeriod?: cdk.Duration;
  readonly useFireLens?: boolean;
  /** FireLens 사이드카 이미지. egress-less VPC 에서는 반드시 사내 ECR(approved/) 경로여야 함 */
  readonly fireLensImage?: ecs.ContainerImage;
  /** ECR pull 을 허용할 추가 리포지토리 ARN (예: approved/* 베이스 이미지, FireLens 이미지) */
  readonly extraPullRepositoryArns?: string[];
  /** FIS 의 ECS 네트워크/CPU 장애 주입 허용 여부 (Lab 09) */
  readonly enableFaultInjection?: boolean;
}

/**
 * "보안 기본값이 켜진" Fargate 서비스.
 *
 * 이 Construct 가 강제하는 것 (Lab 02 / Lab 03 에서 하나씩 해부):
 *  1. Graviton(ARM64) + Linux, 플랫폼 버전 LATEST
 *  2. readonlyRootFilesystem, non-root(65532), capabilities ALL drop, init 프로세스
 *  3. 쓰기 가능한 곳은 /tmp 전용 볼륨 하나뿐
 *  4. ECS Exec 비활성 (enableExecuteCommand=false) → SSM 에이전트가 태스크에 주입되지 않음
 *  5. 실행 역할(execution role) 최소 권한: 지정한 ECR 리포지토리 + 자신의 로그 그룹 + 지정한 시크릿만
 *  6. 태스크 역할(task role) 은 비어 있는 상태로 시작 (필요한 권한만 호출자가 추가)
 *  7. 태그 → 다이제스트 고정(versionConsistency), awsvpc + 전용 SG, 퍼블릭 IP 없음
 *  8. 로그: KMS 암호화된 로그 그룹, non-blocking 모드 + 버퍼 (대규모 트래픽에서 로그 때문에 앱이 멈추지 않도록)
 */
export class HardenedFargateService extends Construct {
  public readonly service: ecs.FargateService;
  public readonly taskDefinition: ecs.FargateTaskDefinition;
  public readonly container: ecs.ContainerDefinition;
  public readonly securityGroup: ec2.SecurityGroup;
  public readonly logGroup: logs.LogGroup;
  public readonly executionRole: iam.Role;
  public readonly taskRole: iam.Role;

  constructor(scope: Construct, id: string, props: HardenedFargateServiceProps) {
    super(scope, id);
    const stack = cdk.Stack.of(this);
    const cpu = props.cpu ?? 512;
    const memoryMiB = props.memoryMiB ?? 1024;

    this.logGroup = new logs.LogGroup(this, 'Logs', {
      logGroupName: `/ecs/${props.serviceName}`,
      encryptionKey: props.key,
      retention: logs.RetentionDays.ONE_MONTH,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    // ---------- 실행 역할: ECS 에이전트가 이미지를 받고 로그를 쓰고 시크릿을 꺼낼 때만 사용
    // AmazonECSTaskExecutionRolePolicy(관리형) 는 ecr:BatchGetImage 를 Resource:"*" 로 허용합니다.
    // 즉 "아무 리포지토리 이미지나 실행" 가능 → 허용 레지스트리 통제(ISMS-P 2.6.7)가 깨집니다.
    this.executionRole = new iam.Role(this, 'ExecutionRole', {
      assumedBy: new iam.ServicePrincipal('ecs-tasks.amazonaws.com', {
        conditions: {
          ArnLike: { 'aws:SourceArn': `arn:${stack.partition}:ecs:${stack.region}:${stack.account}:*` },
          StringEquals: { 'aws:SourceAccount': stack.account },
        },
      }),
      description: `${props.serviceName} execution role (scoped ECR pull + own log group)`,
    });
    this.executionRole.addToPolicy(new iam.PolicyStatement({
      sid: 'EcrAuthToken',
      actions: ['ecr:GetAuthorizationToken'],
      resources: ['*'], // 이 API 는 리소스 단위 권한을 지원하지 않음
    }));
    const pullArns = [props.repository.repositoryArn, ...(props.extraPullRepositoryArns ?? [])];
    this.executionRole.addToPolicy(new iam.PolicyStatement({
      sid: 'EcrPullOnlyAllowedRepos',
      actions: ['ecr:BatchGetImage', 'ecr:GetDownloadUrlForLayer', 'ecr:BatchCheckLayerAvailability'],
      resources: pullArns,
    }));
    allowKey(this.executionRole, props.key, 'kms:Decrypt'); // KMS 로 암호화된 ECR 레이어 복호화
    this.logGroup.grantWrite(this.executionRole);

    // ---------- 태스크 역할: 애플리케이션 코드가 쓰는 권한. 기본은 "아무것도 없음"
    this.taskRole = new iam.Role(this, 'TaskRole', {
      assumedBy: new iam.ServicePrincipal('ecs-tasks.amazonaws.com', {
        conditions: {
          ArnLike: { 'aws:SourceArn': `arn:${stack.partition}:ecs:${stack.region}:${stack.account}:*` },
          StringEquals: { 'aws:SourceAccount': stack.account },
        },
      }),
      description: `${props.serviceName} task role (least privilege)`,
    });
    // 태스크 역할에 ssmmessages:* 가 없으면 설령 enableExecuteCommand 가 켜져도 Exec 세션이 열리지 않습니다.
    // 반대로 "Exec 되게 해 주세요" 요청이 오면 이 줄이 바로 리뷰 포인트입니다.
    this.taskRole.addToPrincipalPolicy(new iam.PolicyStatement({
      sid: 'DenyExecChannel',
      effect: iam.Effect.DENY,
      actions: ['ssmmessages:*'],
      resources: ['*'],
    }));

    // ---------- 태스크 정의
    this.taskDefinition = new ecs.FargateTaskDefinition(this, 'TaskDef', {
      family: props.serviceName,
      cpu,
      memoryLimitMiB: memoryMiB,
      runtimePlatform: {
        cpuArchitecture: ecs.CpuArchitecture.ARM64,
        operatingSystemFamily: ecs.OperatingSystemFamily.LINUX,
      },
      executionRole: this.executionRole,
      taskRole: this.taskRole,
      ephemeralStorageGiB: 21,
      enableFaultInjection: props.enableFaultInjection ?? false,
      volumes: [{ name: 'tmp' }],
    });

    const logging = props.useFireLens
      ? ecs.LogDrivers.firelens({
        options: {
          Name: 'cloudwatch_logs',
          region: stack.region,
          log_group_name: this.logGroup.logGroupName,
          log_stream_prefix: 'app/',
          auto_create_group: 'false',
        },
      })
      : ecs.LogDrivers.awsLogs({
        logGroup: this.logGroup,
        streamPrefix: 'app',
        // non-blocking: CloudWatch 지연/스로틀 시 stdout write 에서 앱이 블록되지 않음 (대신 버퍼 초과분은 유실)
        mode: ecs.AwsLogDriverMode.NON_BLOCKING,
        maxBufferSize: cdk.Size.mebibytes(25),
      });

    this.container = this.taskDefinition.addContainer('app', {
      containerName: 'app',
      image: ecs.ContainerImage.fromEcrRepository(props.repository, props.imageTag),
      // ECS 가 배포 시점에 태그를 다이제스트로 고정 → 같은 배포 안에서는 모든 태스크가 동일 이미지
      versionConsistency: ecs.VersionConsistency.ENABLED,
      essential: true,
      readonlyRootFilesystem: true,
      user: '65532:65532',
      privileged: false,
      linuxParameters: new ecs.LinuxParameters(this, 'LinuxParams', { initProcessEnabled: true }),
      portMappings: [{ name: 'http', containerPort: 8080, protocol: ecs.Protocol.TCP, appProtocol: ecs.AppProtocol.http }],
      environment: {
        PORT: '8080',
        SERVICE_NAME: props.serviceName,
        // Go 런타임 튜닝: GOMEMLIMIT 를 태스크 메모리의 ~80% 로 → OOMKill 전에 GC 가 먼저 돈다
        GOMEMLIMIT: `${Math.floor(memoryMiB * 0.8)}MiB`,
        ...(props.environment ?? {}),
      },
      secrets: props.secrets,
      logging,
      // distroless 에는 셸/curl 이 없으므로 앱 바이너리 자체의 헬스체크 모드를 사용
      healthCheck: {
        command: ['/app', '-healthcheck'],
        interval: cdk.Duration.seconds(10),
        timeout: cdk.Duration.seconds(3),
        retries: 3,
        startPeriod: cdk.Duration.seconds(10),
      },
      // Fargate 최대 120초. ALB deregistration delay(30s) + 앱 drain 시간보다 길어야 함
      stopTimeout: cdk.Duration.seconds(45),
      ulimits: [{ name: ecs.UlimitName.NOFILE, softLimit: 65535, hardLimit: 65535 }],
      dockerLabels: { 'workshop.ecsdd/tier': props.serviceName },
    });
    // Fargate 는 기본적으로 Docker 기본 capability 세트를 부여합니다. 앱에 필요한 것은 0개.
    this.container.linuxParameters?.dropCapabilities(ecs.Capability.ALL);
    this.container.addMountPoints({ containerPath: '/tmp', sourceVolume: 'tmp', readOnly: false });

    if (props.useFireLens) {
      // FireLens 이미지는 pull-through cache(ingest/) → 승인(approved/) 경로에서 가져오도록 설계 (Lab 04)
      this.taskDefinition.addFirelensLogRouter('log-router', {
        containerName: 'log-router',
        image: props.fireLensImage ?? ecs.ContainerImage.fromRegistry('public.ecr.aws/aws-observability/aws-for-fluent-bit:stable'),
        essential: true,
        memoryReservationMiB: 64,
        readonlyRootFilesystem: false,
        firelensConfig: {
          type: ecs.FirelensLogRouterType.FLUENTBIT,
          options: { enableECSLogMetadata: true },
        },
        logging: ecs.LogDrivers.awsLogs({ logGroup: this.logGroup, streamPrefix: 'firelens' }),
        // 사이드카가 죽어도 태스크 전체를 재시작하지 않고 컨테이너만 재시작 (container restart policy)
        enableRestartPolicy: true,
        restartAttemptPeriod: cdk.Duration.seconds(60),
      });
      this.logGroup.grantWrite(this.taskRole);
    }

    // ---------- 네트워크
    this.securityGroup = new ec2.SecurityGroup(this, 'Sg', {
      vpc: props.vpc,
      description: `${props.serviceName} tasks`,
      allowAllOutbound: false,
    });
    // 아웃바운드는 VPC 내부 HTTPS(엔드포인트) + S3 프리픽스 리스트 + VPC 내부 8080(서비스 간) 만
    this.securityGroup.addEgressRule(ec2.Peer.ipv4(props.vpc.vpcCidrBlock), ec2.Port.tcp(443), 'VPC endpoints');
    this.securityGroup.addEgressRule(ec2.Peer.ipv4(props.vpc.vpcCidrBlock), ec2.Port.tcp(8080), 'east-west via Service Connect');
    const s3PrefixList = ec2.PrefixList.fromLookup(this, 'S3PrefixList', {
      prefixListName: `com.amazonaws.${stack.region}.s3`,
    });
    this.securityGroup.addEgressRule(ec2.Peer.prefixList(s3PrefixList.prefixListId), ec2.Port.tcp(443), 'S3 gateway endpoint (ECR layers)');

    // ---------- 서비스
    this.service = new ecs.FargateService(this, 'Service', {
      serviceName: props.serviceName,
      cluster: props.cluster,
      taskDefinition: this.taskDefinition,
      desiredCount: props.desiredCount,
      platformVersion: ecs.FargatePlatformVersion.LATEST,
      assignPublicIp: false,
      vpcSubnets: { subnetGroupName: 'app' },
      securityGroups: [this.securityGroup],
      enableExecuteCommand: false,
      propagateTags: ecs.PropagatedTagSource.SERVICE,
      enableECSManagedTags: true,
      capacityProviderStrategies: props.capacityProviderStrategies,
      minHealthyPercent: 100,
      maxHealthyPercent: 200,
      // 태스크가 아예 못 뜨는 배포(이미지 없음, 권한 오류 등)를 빠르게 실패시키고 자동 롤백
      circuitBreaker: { enable: true, rollback: true },
      deploymentStrategy: props.deploymentStrategy,
      canaryConfiguration: props.canaryConfiguration,
      linearConfiguration: props.linearConfiguration,
      bakeTime: props.bakeTime,
      healthCheckGracePeriod: props.healthCheckGracePeriod,
      availabilityZoneRebalancing: ecs.AvailabilityZoneRebalancing.ENABLED,
      serviceConnectConfiguration: {
        logDriver: ecs.LogDrivers.awsLogs({ logGroup: this.logGroup, streamPrefix: 'sc-proxy' }),
        services: props.serviceConnectName
          ? [{
            portMappingName: 'http',
            discoveryName: props.serviceConnectName,
            dnsName: props.serviceConnectName,
            port: 8080,
            idleTimeout: cdk.Duration.seconds(90),
            perRequestTimeout: cdk.Duration.seconds(15),
            tls: props.serviceConnectTls,
          }]
          : undefined,
      },
    });
    // 실측 함정: 태스크 정의는 실행 역할 ARN 만 참조하므로, 역할의 DefaultPolicy(시크릿·ECR 권한)가
    // 만들어지기 전에 서비스가 첫 태스크를 띄울 수 있다 → ResourceInitializationError(AccessDenied).
    // BLUE_GREEN 으로 처음 생성할 때는 롤백할 이전 리비전이 없어 "No rollback candidate" 로 스택이 실패한다.
    this.service.node.addDependency(this.executionRole);
  }
}

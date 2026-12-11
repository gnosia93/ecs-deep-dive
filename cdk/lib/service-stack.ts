import * as path from 'path';
import * as cdk from 'aws-cdk-lib';
import * as appscaling from 'aws-cdk-lib/aws-applicationautoscaling';
import * as cw from 'aws-cdk-lib/aws-cloudwatch';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as elbv2 from 'aws-cdk-lib/aws-elasticloadbalancingv2';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import { Construct } from 'constructs';
import { WorkshopConfig } from './config';
import { HardenedFargateService } from './constructs/hardened-fargate-service';
import { EcsSecurityGuard } from './aspects/ecs-security-guard';
import { FoundationStack } from './foundation-stack';

export interface ServiceStackProps extends cdk.StackProps {
  readonly config: WorkshopConfig;
  readonly foundation: FoundationStack;
}

/**
 * Lab 02 ~ Lab 08 의 주 무대.
 *
 *   Internet ─▶ ALB :80 (prod) ─┬─▶ TG blue  ─▶ api tasks ──(Service Connect)──▶ backend tasks
 *               ALB :8080 (test)─┴─▶ TG green ─▶ (새 리비전)
 */
export class ServiceStack extends cdk.Stack {
  public readonly api: HardenedFargateService;
  public readonly backend: HardenedFargateService;
  public readonly errorAlarm: cw.Alarm;

  constructor(scope: Construct, id: string, props: ServiceStackProps) {
    super(scope, id, props);
    const { config, foundation: f } = props;
    const p = config.prefix;
    const approvedRepos = `arn:${this.partition}:ecr:${this.region}:${this.account}:repository/approved/*`;

    // ------------------------------------------------------------ 용량 전략 (Lab 06)
    const capacity: ecs.CapacityProviderStrategy[] = config.useSpot
      ? [
        // base: 항상 On-Demand 로 띄울 최소 태스크 수 → Spot 회수가 몰려도 서비스는 유지
        { capacityProvider: 'FARGATE', base: 2, weight: 1 },
        { capacityProvider: 'FARGATE_SPOT', weight: 3 },
      ]
      : [{ capacityProvider: 'FARGATE', weight: 1 }];

    // ------------------------------------------------------------ 시크릿 (평문 env 대신)
    const apiKey = new secretsmanager.Secret(this, 'UpstreamApiKey', {
      secretName: `${p}/api/upstream-api-key`,
      // 시크릿은 AWS 관리형 키(aws/secretsmanager)로 암호화. CMK 를 쓰려면 실행 역할에 kms:Decrypt 추가
      generateSecretString: { passwordLength: 32, excludePunctuation: true },
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    const fireLensImage = ecs.ContainerImage.fromRegistry(
      `${this.account}.dkr.ecr.${this.region}.amazonaws.com/approved/aws-observability/aws-for-fluent-bit:stable`);

    // ------------------------------------------------------------ backend (내부 전용)
    this.backend = new HardenedFargateService(this, 'Backend', {
      serviceName: `${p}-backend`,
      cluster: f.cluster,
      vpc: f.vpc,
      repository: f.appRepo,
      imageTag: config.imageTag,
      key: f.key,
      desiredCount: Math.max(2, Math.floor(config.desiredCount / 2)),
      serviceConnectName: 'backend',
      capacityProviderStrategies: capacity,
      environment: { ROLE: 'backend', COLOR: 'n/a' },
      useFireLens: config.useFireLens,
      fireLensImage,
      extraPullRepositoryArns: [approvedRepos],
    });

    // ------------------------------------------------------------ api (ALB 뒤)
    const strategy = {
      ROLLING: ecs.DeploymentStrategy.ROLLING,
      BLUE_GREEN: ecs.DeploymentStrategy.BLUE_GREEN,
      CANARY: ecs.DeploymentStrategy.CANARY,
      LINEAR: ecs.DeploymentStrategy.LINEAR,
    }[config.deploymentStrategy];
    const progressive = strategy !== ecs.DeploymentStrategy.ROLLING;

    this.api = new HardenedFargateService(this, 'Api', {
      serviceName: `${p}-api`,
      cluster: f.cluster,
      vpc: f.vpc,
      repository: f.appRepo,
      imageTag: config.imageTag,
      key: f.key,
      desiredCount: config.desiredCount,
      capacityProviderStrategies: capacity,
      environment: {
        ROLE: 'api',
        UPSTREAM_URL: 'http://backend:8080',
        // Lab 07: 이 값을 바꿔 "불량 릴리스"를 만들고 자동 롤백을 관찰합니다
        FAIL_RATE: String(this.node.tryGetContext('failRate') ?? '0'),
        COLOR: String(this.node.tryGetContext('color') ?? 'blue'),
      },
      secrets: { UPSTREAM_API_KEY: ecs.Secret.fromSecretsManager(apiKey) },
      deploymentStrategy: strategy,
      canaryConfiguration: strategy === ecs.DeploymentStrategy.CANARY
        ? { stepPercent: 10, stepBakeTime: cdk.Duration.minutes(3) } : undefined,
      linearConfiguration: strategy === ecs.DeploymentStrategy.LINEAR
        ? { stepPercent: 25, stepBakeTime: cdk.Duration.minutes(2) } : undefined,
      bakeTime: progressive ? cdk.Duration.minutes(5) : undefined,
      healthCheckGracePeriod: cdk.Duration.seconds(20),
      useFireLens: config.useFireLens,
      fireLensImage,
      extraPullRepositoryArns: [approvedRepos],
      enableFaultInjection: true, // Lab 09 (FIS). SSM 에이전트 사이드카 없이는 네트워크 장애 주입이 동작하지 않음
    });

    // east-west: api → backend 만 허용 (Kubernetes NetworkPolicy 에 해당, ISMS-P 2.6.1)
    this.backend.securityGroup.addIngressRule(this.api.securityGroup, ec2.Port.tcp(8080), 'api to backend only');
    this.api.securityGroup.addIngressRule(f.albSg, ec2.Port.tcp(8080), 'ALB to api');
    // ALB SG 는 Foundation 소유. addEgressRule 을 쓰면 Foundation 이 이 스택을 참조해 순환이 생기므로 L1 로 이 스택에 생성
    new ec2.CfnSecurityGroupEgress(this, 'AlbToApiEgress', {
      groupId: f.albSg.securityGroupId,
      ipProtocol: 'tcp', fromPort: 8080, toPort: 8080,
      destinationSecurityGroupId: this.api.securityGroup.securityGroupId,
      description: 'ALB to api tasks',
    });

    // ------------------------------------------------------------ ALB 타깃 그룹 (blue / green)
    const mkTg = (name: string) => new elbv2.ApplicationTargetGroup(this, `Tg${name}`, {
      targetGroupName: `${p}-api-${name.toLowerCase()}`,
      vpc: f.vpc,
      port: 8080,
      protocol: elbv2.ApplicationProtocol.HTTP,
      targetType: elbv2.TargetType.IP,
      // 기본 300초는 배포/스케일인을 5분씩 늦춥니다. 앱의 drain 시간과 맞춰 30초로 (Lab 06)
      deregistrationDelay: cdk.Duration.seconds(30),
      healthCheck: {
        path: '/healthz',
        interval: cdk.Duration.seconds(10),
        timeout: cdk.Duration.seconds(5),
        healthyThresholdCount: 2,
        unhealthyThresholdCount: 2,
        healthyHttpCodes: '200',
      },
      loadBalancingAlgorithmType: elbv2.TargetGroupLoadBalancingAlgorithmType.LEAST_OUTSTANDING_REQUESTS,
    });
    const blue = mkTg('Blue');
    const green = mkTg('Green');

    const prodRule = new elbv2.ApplicationListenerRule(this, 'ProdRule', {
      listener: f.prodListener,
      priority: 10,
      conditions: [elbv2.ListenerCondition.pathPatterns(['/*'])],
      action: elbv2.ListenerAction.weightedForward([
        { targetGroup: blue, weight: 100 },
        { targetGroup: green, weight: 0 },
      ]),
    });
    const testRule = new elbv2.ApplicationListenerRule(this, 'TestRule', {
      listener: f.testListener,
      priority: 10,
      conditions: [elbv2.ListenerCondition.pathPatterns(['/*'])],
      action: elbv2.ListenerAction.weightedForward([
        { targetGroup: blue, weight: 100 },
        { targetGroup: green, weight: 0 },
      ]),
    });

    const target = this.api.service.loadBalancerTarget({
      containerName: 'app',
      containerPort: 8080,
      alternateTarget: progressive
        ? new ecs.AlternateTarget('Green', {
          alternateTargetGroup: green,
          productionListener: ecs.ListenerRuleConfiguration.applicationListenerRule(prodRule),
          testListener: ecs.ListenerRuleConfiguration.applicationListenerRule(testRule),
        })
        : undefined,
    });
    target.attachToApplicationTargetGroup(blue);

    // ------------------------------------------------------------ 배포 안전장치 (Lab 07)
    const albDim = { LoadBalancer: f.alb.loadBalancerFullName };
    const target5xx = new cw.Metric({
      namespace: 'AWS/ApplicationELB', metricName: 'HTTPCode_Target_5XX_Count',
      dimensionsMap: albDim, statistic: 'Sum', period: cdk.Duration.minutes(1),
    });
    const requests = new cw.Metric({
      namespace: 'AWS/ApplicationELB', metricName: 'RequestCount',
      dimensionsMap: albDim, statistic: 'Sum', period: cdk.Duration.minutes(1),
    });
    const errorRate = new cw.MathExpression({
      expression: 'IF(req > 20, 100 * err / req, 0)',
      usingMetrics: { err: target5xx, req: requests },
      period: cdk.Duration.minutes(1),
      label: 'Target 5xx rate (%)',
    });
    this.errorAlarm = new cw.Alarm(this, 'Api5xxRate', {
      alarmName: `${p}-api-5xx-rate`,
      alarmDescription: 'api 5xx 비율 > 5% (배포 롤백 + FIS 중지 조건)',
      metric: errorRate,
      threshold: 5,
      evaluationPeriods: 2,
      datapointsToAlarm: 2,
      treatMissingData: cw.TreatMissingData.NOT_BREACHING,
    });
    // alarmName 토큰 대신 리터럴을 써야 서비스<->알람 순환 참조가 생기지 않습니다
    this.api.service.enableDeploymentAlarms([`${p}-api-5xx-rate`], {
      behavior: ecs.AlarmBehavior.ROLLBACK_ON_ALARM,
    });

    if (progressive) {
      // 테스트 리스너로 새 리비전에 스모크 테스트 → 실패하면 운영 트래픽 전환 전에 롤백
      // 실측 함정: ECS 가 훅 Lambda 를 호출할 때 쓰는 역할의 lambda:InvokeFunction 권한은 별도 리소스(DefaultPolicy)다.
      // CDK 기본값은 이 역할을 합성 시점에 지연 생성하므로 서비스와의 의존성이 없고, 서비스가 정책보다 먼저 만들어지면
      // 첫 배포의 훅 호출이 거부 → FAILED → "No rollback candidate" 로 스택 생성이 실패한다.
      // 역할을 직접 만들어 넘기고, 서비스가 역할(과 그 정책)에 의존하게 한다.
      const hookInvokeRole = (id: string, fn: lambda.IFunction) => {
        const role = new iam.Role(this, `${id}InvokeRole`, { assumedBy: new iam.ServicePrincipal('ecs.amazonaws.com') });
        fn.grantInvoke(role);
        this.api.service.node.addDependency(role);
        return role;
      };
      const smoke = new lambda.Function(this, 'SmokeTestHook', {
        functionName: `${p}-bg-smoke-test`,
        runtime: lambda.Runtime.PYTHON_3_14,
        architecture: lambda.Architecture.ARM_64,
        handler: 'smoke_test.handler',
        code: lambda.Code.fromAsset(path.join(__dirname, '..', 'lambda', 'bg-hooks')),
        timeout: cdk.Duration.seconds(60),
        environment: { TEST_URL: `http://${f.alb.loadBalancerDnsName}:8080`, REQUESTS: '30' },
        logGroup: new logs.LogGroup(this, 'SmokeTestLogs', { logGroupName: `/aws/lambda/${p}-bg-smoke-test`, retention: logs.RetentionDays.ONE_WEEK, removalPolicy: cdk.RemovalPolicy.DESTROY }),
      });
      this.api.service.addLifecycleHook(new ecs.DeploymentLifecycleLambdaTarget(smoke, 'SmokeTest', {
        lifecycleStages: [ecs.DeploymentLifecycleStage.POST_TEST_TRAFFIC_SHIFT],
        role: hookInvokeRole('SmokeTest', smoke),
      }));

      // 스케일업 전에 "배포하려는 이미지 다이제스트"의 취약점 결과를 확인하는 배포 게이트 (ISMS-P 2.10.8)
      const gate = new lambda.Function(this, 'ImageGateHook', {
        functionName: `${p}-bg-image-gate`,
        runtime: lambda.Runtime.PYTHON_3_14,
        architecture: lambda.Architecture.ARM_64,
        handler: 'image_gate.handler',
        code: lambda.Code.fromAsset(path.join(__dirname, '..', 'lambda', 'bg-hooks')),
        timeout: cdk.Duration.seconds(60),
        environment: { MAX_CRITICAL: '0', MAX_HIGH: String(this.node.tryGetContext('maxHigh') ?? '10') },
        logGroup: new logs.LogGroup(this, 'ImageGateLogs', { logGroupName: `/aws/lambda/${p}-bg-image-gate`, retention: logs.RetentionDays.ONE_WEEK, removalPolicy: cdk.RemovalPolicy.DESTROY }),
      });
      gate.addToRolePolicy(new iam.PolicyStatement({
        // DescribeTaskDefinition: PRE_SCALE_UP 에서는 리비전에 다이제스트가 없어 태스크 정의에서 이미지를 읽는다
        actions: ['ecs:DescribeServiceRevisions', 'ecs:DescribeServiceDeployments', 'ecs:DescribeTaskDefinition'],
        resources: ['*'], // 리소스 수준 권한 미지원
      }));
      gate.addToRolePolicy(new iam.PolicyStatement({
        // 게이트가 들여다볼 수 있는 이미지도 "실행 허용 리포지토리"와 같은 범위로 제한
        actions: ['ecr:DescribeImageScanFindings', 'ecr:DescribeImages', 'ecr:BatchGetImage'],
        resources: [f.appRepo.repositoryArn, approvedRepos],
      }));
      this.api.service.addLifecycleHook(new ecs.DeploymentLifecycleLambdaTarget(gate, 'ImageGate', {
        lifecycleStages: [ecs.DeploymentLifecycleStage.PRE_SCALE_UP],
        role: hookInvokeRole('ImageGate', gate),
      }));

    }

    // ------------------------------------------------------------ 오토스케일링 (Lab 06)
    for (const [name, svc, min, max] of [
      ['Api', this.api, config.minCapacity, config.maxCapacity],
      ['Backend', this.backend, 2, Math.max(4, Math.floor(config.maxCapacity / 2))],
    ] as const) {
      const scalable = new appscaling.ScalableTarget(this, `${name}Scalable`, {
        serviceNamespace: appscaling.ServiceNamespace.ECS,
        resourceId: `service/${f.cluster.clusterName}/${svc.service.serviceName}`,
        scalableDimension: 'ecs:service:DesiredCount',
        minCapacity: min,
        maxCapacity: max,
      });
      scalable.node.addDependency(svc.service);

      // (1) CPU 타깃 추적 - 기본 안전망
      scalable.scaleToTrackMetric('Cpu', {
        predefinedMetric: appscaling.PredefinedMetric.ECS_SERVICE_AVERAGE_CPU_UTILIZATION,
        targetValue: 55,
        scaleOutCooldown: cdk.Duration.seconds(60),
        scaleInCooldown: cdk.Duration.seconds(300),
      });

      if (name === 'Api') {
        // (2) 요청 수 기반 타깃 추적 (metric math).
        // ALBRequestCountPerTarget 은 "타깃 그룹" 차원이라 blue/green 이 교대되면 지표가 끊깁니다.
        // 그래서 ALB 전체 요청 수 / 실행 중 태스크 수 로 직접 계산합니다.
        const rpmPerTask = Number(this.node.tryGetContext('requestsPerTaskPerMinute') ?? 3000);
        new appscaling.CfnScalingPolicy(this, 'ApiRequestsPerTask', {
          policyName: `${p}-api-requests-per-task`,
          policyType: 'TargetTrackingScaling',
          scalingTargetId: scalable.scalableTargetId,
          targetTrackingScalingPolicyConfiguration: {
            targetValue: rpmPerTask,
            // 실측 함정: 분모(Container Insights RunningTaskCount)가 1~3분 늦게 따라온다.
            // 쿨다운이 짧으면 "늘리기 전 태스크 수로 나눈 값" x "이미 늘린 용량"으로 또 늘려 과잉 확장(3→7→17)된다.
            // 쿨다운 동안은 직전에 늘린 용량이 다음 계산에 반영되므로, 지표 지연보다 길게(240s) 둔다.
            scaleOutCooldown: 240,
            scaleInCooldown: 300,
            customizedMetricSpecification: {
              metrics: [
                {
                  id: 'req', returnData: false,
                  metricStat: {
                    metric: { namespace: 'AWS/ApplicationELB', metricName: 'RequestCount', dimensions: [{ name: 'LoadBalancer', value: f.alb.loadBalancerFullName }] },
                    stat: 'Sum',
                  },
                },
                {
                  id: 'tasks', returnData: false,
                  metricStat: {
                    metric: { namespace: 'ECS/ContainerInsights', metricName: 'RunningTaskCount', dimensions: [{ name: 'ClusterName', value: f.cluster.clusterName }, { name: 'ServiceName', value: svc.service.serviceName }] },
                    stat: 'Average',
                  },
                },
                { id: 'rpt', expression: 'IF(tasks > 0, req / tasks, req)', label: 'requests per task per minute', returnData: true },
              ],
            },
          },
        });

        // (3) 예측 스케일링 - 우선 ForecastOnly 로 켜서 예측치를 관찰한 뒤 ForecastAndScale 로 전환
        new appscaling.CfnScalingPolicy(this, 'ApiPredictive', {
          policyName: `${p}-api-predictive`,
          policyType: 'PredictiveScaling',
          scalingTargetId: scalable.scalableTargetId,
          predictiveScalingPolicyConfiguration: {
            mode: String(this.node.tryGetContext('predictiveMode') ?? 'ForecastOnly'),
            schedulingBufferTime: 300,
            maxCapacityBreachBehavior: 'HonorMaxCapacity',
            metricSpecifications: [{
              targetValue: 55,
              predefinedMetricPairSpecification: { predefinedMetricType: 'ECSServiceCPUUtilization' },
            }],
          },
        });
      }
    }

    // ------------------------------------------------------------ 관측 (Lab 08)
    const latency = (stat: string) => new cw.Metric({
      namespace: 'AWS/ApplicationELB', metricName: 'TargetResponseTime', dimensionsMap: albDim,
      statistic: stat, period: cdk.Duration.minutes(1), label: stat,
    });
    const ci = (metricName: string, service: string, stat = 'Average') => new cw.Metric({
      namespace: 'ECS/ContainerInsights', metricName, statistic: stat, period: cdk.Duration.minutes(1),
      dimensionsMap: { ClusterName: f.cluster.clusterName, ServiceName: service }, label: `${service} ${metricName}`,
    });
    new cw.Dashboard(this, 'Dashboard', {
      dashboardName: `${p}-overview`,
      defaultInterval: cdk.Duration.hours(1),
      widgets: [
        [
          new cw.GraphWidget({ title: 'ALB requests / min', left: [requests], width: 8 }),
          new cw.GraphWidget({ title: 'Target 5xx rate (%)', left: [errorRate], leftAnnotations: [{ value: 5, label: 'rollback' }], width: 8 }),
          new cw.GraphWidget({ title: 'Latency (s)', left: [latency('p50'), latency('p99')], width: 8 }),
        ],
        [
          new cw.GraphWidget({ title: 'Running tasks', left: [ci('RunningTaskCount', this.api.service.serviceName), ci('RunningTaskCount', this.backend.service.serviceName)], width: 8 }),
          new cw.GraphWidget({ title: 'CPU utilized (units)', left: [ci('CpuUtilized', this.api.service.serviceName), ci('CpuUtilized', this.backend.service.serviceName)], width: 8 }),
          new cw.GraphWidget({ title: 'Memory utilized (MiB)', left: [ci('MemoryUtilized', this.api.service.serviceName), ci('MemoryUtilized', this.backend.service.serviceName)], width: 8 }),
        ],
        [
          new cw.LogQueryWidget({
            title: 'api 버전/색상별 요청 수와 p99 지연 (블루/그린 관찰)',
            logGroupNames: [this.api.logGroup.logGroupName],
            queryLines: [
              'filter msg = "access"',
              'stats count(*) as requests, pct(duration_ms, 99) as p99_ms by version, color, bin(1m)',
            ],
            width: 24,
          }),
        ],
      ],
    });

    new logs.QueryDefinition(this, 'QueryAccessRecord', {
      queryDefinitionName: `${p}/접속기록-ISMS-P-2.9.4`,
      logGroups: [this.api.logGroup],
      queryString: new logs.QueryString({
        fields: ['@timestamp', 'user', 'client_ip', 'method', 'path', 'status', 'task_id'],
        filterStatements: ['msg = "access"'],
        sort: '@timestamp desc',
        limit: 1000,
      }),
    });
    new logs.QueryDefinition(this, 'QueryErrors', {
      queryDefinitionName: `${p}/5xx-by-task`,
      logGroups: [this.api.logGroup],
      queryString: new logs.QueryString({
        filterStatements: ['msg = "access" and status >= 500'],
        statsStatements: ['count(*) as errors by task_id, version, az'],
        sort: 'errors desc',
      }),
    });

    // ------------------------------------------------------------ Lab 10: Managed Instances 데모
    if (f.managedInstancesProvider) {
      const miTd = new ecs.TaskDefinition(this, 'MiTaskDef', {
        family: `${p}-mi-demo`,
        compatibility: ecs.Compatibility.MANAGED_INSTANCES,
        networkMode: ecs.NetworkMode.AWS_VPC,
        cpu: '512',
        memoryMiB: '1024',
        runtimePlatform: { cpuArchitecture: ecs.CpuArchitecture.ARM64, operatingSystemFamily: ecs.OperatingSystemFamily.LINUX },
        executionRole: this.backend.executionRole,
      });
      const c = miTd.addContainer('app', {
        image: ecs.ContainerImage.fromEcrRepository(f.appRepo, config.imageTag),
        memoryReservationMiB: 256,
        readonlyRootFilesystem: true,
        user: '65532:65532',
        linuxParameters: new ecs.LinuxParameters(this, 'MiLinux', { initProcessEnabled: true }),
        portMappings: [{ containerPort: 8080 }],
        environment: { ROLE: 'managed-instances-demo', SERVICE_NAME: `${p}-mi-demo` },
        logging: ecs.LogDrivers.awsLogs({ logGroup: this.backend.logGroup, streamPrefix: 'mi' }),
      });
      c.linuxParameters?.dropCapabilities(ecs.Capability.ALL);
      new ecs.FargateService(this, 'MiService', {
        serviceName: `${p}-mi-demo`,
        cluster: f.cluster,
        taskDefinition: miTd,
        desiredCount: 2,
        minHealthyPercent: 100,
        securityGroups: [this.backend.securityGroup],
        vpcSubnets: { subnetGroupName: 'app' },
        capacityProviderStrategies: [{ capacityProvider: f.managedInstancesProvider.capacityProviderName, weight: 1 }],
      });
    }

    cdk.Aspects.of(this).add(new EcsSecurityGuard('error'));

    new cdk.CfnOutput(this, 'ApiService', { value: this.api.service.serviceName });
    new cdk.CfnOutput(this, 'BackendService', { value: this.backend.service.serviceName });
    new cdk.CfnOutput(this, 'DeploymentStrategy', { value: config.deploymentStrategy });
  }
}

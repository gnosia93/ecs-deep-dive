import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecr from 'aws-cdk-lib/aws-ecr';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as elbv2 from 'aws-cdk-lib/aws-elasticloadbalancingv2';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as kms from 'aws-cdk-lib/aws-kms';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as sd from 'aws-cdk-lib/aws-servicediscovery';
import { Construct } from 'constructs';
import { WorkshopConfig } from './config';

export interface FoundationStackProps extends cdk.StackProps {
  readonly config: WorkshopConfig;
}

/**
 * Lab 00 - 공통 기반
 *
 *  - 3AZ VPC: public(ALB 전용) / private(태스크). natGateways=0 이면 인터넷 경로가 전혀 없음
 *  - VPC 엔드포인트: ECR, S3, Logs, STS, Secrets Manager, KMS, SSM(break-glass 용), GuardDuty 는 별도
 *  - 고객 관리형 KMS 키 하나: ECR, Logs, Fargate ephemeral storage, ECS Exec 세션 암호화
 *  - ECR: 앱 리포지토리(IMMUTABLE, KMS, scan on push)
 *  - ECS 클러스터: Container Insights(enhanced), Exec 감사 로깅 강제, Fargate 스토리지 CMK
 *  - ALB: 운영 리스너(80) + 테스트 리스너(8080) + blue/green 타깃 그룹
 */
export class FoundationStack extends cdk.Stack {
  public readonly vpc: ec2.Vpc;
  public readonly key: kms.Key;
  public readonly appRepo: ecr.Repository;
  public readonly cluster: ecs.Cluster;
  public readonly namespace: sd.HttpNamespace;
  public readonly alb: elbv2.ApplicationLoadBalancer;
  public readonly albSg: ec2.SecurityGroup;
  public readonly prodListener: elbv2.ApplicationListener;
  public readonly testListener: elbv2.ApplicationListener;
  public readonly execAuditLogGroup: logs.LogGroup;
  public readonly endpointSg: ec2.SecurityGroup;
  public readonly managedInstancesProvider?: ecs.ManagedInstancesCapacityProvider;

  constructor(scope: Construct, id: string, props: FoundationStackProps) {
    super(scope, id, props);
    const { config } = props;
    const p = config.prefix;

    // ------------------------------------------------------------------ KMS
    this.key = new kms.Key(this, 'WorkshopKey', {
      alias: `alias/${p}-workshop`,
      description: 'ECS deep dive: ECR, CloudWatch Logs, Fargate ephemeral storage, ECS Exec',
      enableKeyRotation: true,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      pendingWindow: cdk.Duration.days(7),
    });
    // CloudWatch Logs 가 이 키로 로그 그룹을 암호화할 수 있게 허용 (암호화 컨텍스트로 범위 제한)
    this.key.addToResourcePolicy(new iam.PolicyStatement({
      sid: 'AllowCloudWatchLogs',
      principals: [new iam.ServicePrincipal(`logs.${this.region}.amazonaws.com`)],
      actions: ['kms:Encrypt*', 'kms:Decrypt*', 'kms:ReEncrypt*', 'kms:GenerateDataKey*', 'kms:Describe*'],
      resources: ['*'],
      conditions: {
        ArnLike: { 'kms:EncryptionContext:aws:logs:arn': `arn:${this.partition}:logs:${this.region}:${this.account}:log-group:*` },
      },
    }));
    // EventBridge 가 이 키로 암호화된 SNS 토픽(보안 알림)에 게시할 수 있게 허용
    this.key.addToResourcePolicy(new iam.PolicyStatement({
      sid: 'AllowEventBridgeToEncryptedSns',
      principals: [new iam.ServicePrincipal('events.amazonaws.com')],
      actions: ['kms:GenerateDataKey*', 'kms:Decrypt'],
      resources: ['*'],
      conditions: { StringEquals: { 'aws:SourceAccount': this.account } },
    }));
    // Fargate ephemeral storage 를 고객 관리형 키로 암호화 (클러스터 이름으로 범위 제한)
    const clusterName = `${p}-cluster`;
    const fargateCtx = {
      'kms:EncryptionContext:aws:ecs:clusterAccount': [this.account],
      'kms:EncryptionContext:aws:ecs:clusterName': [clusterName],
    };
    this.key.addToResourcePolicy(new iam.PolicyStatement({
      sid: 'AllowFargateGenerateDataKey',
      principals: [new iam.ServicePrincipal('fargate.amazonaws.com')],
      actions: ['kms:GenerateDataKeyWithoutPlaintext'],
      resources: ['*'],
      conditions: { StringEquals: fargateCtx },
    }));
    this.key.addToResourcePolicy(new iam.PolicyStatement({
      sid: 'AllowFargateCreateGrant',
      principals: [new iam.ServicePrincipal('fargate.amazonaws.com')],
      actions: ['kms:CreateGrant'],
      resources: ['*'],
      conditions: {
        StringEquals: fargateCtx,
        'ForAllValues:StringEquals': { 'kms:GrantOperations': ['Decrypt'] },
      },
    }));
    this.key.addToResourcePolicy(new iam.PolicyStatement({
      sid: 'AllowFargateDescribeKey',
      principals: [new iam.ServicePrincipal('fargate.amazonaws.com')],
      actions: ['kms:DescribeKey'],
      resources: ['*'],
    }));

    // ------------------------------------------------------------------ VPC
    const flowLogBucket = new s3.Bucket(this, 'FlowLogBucket', {
      encryption: s3.BucketEncryption.S3_MANAGED,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      enforceSSL: true,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
      lifecycleRules: [{ expiration: cdk.Duration.days(30) }],
    });

    this.vpc = new ec2.Vpc(this, 'Vpc', {
      vpcName: `${p}-vpc`,
      ipAddresses: ec2.IpAddresses.cidr('10.40.0.0/16'),
      maxAzs: 3,
      natGateways: config.natGateways,
      restrictDefaultSecurityGroup: true,
      subnetConfiguration: [
        { name: 'public', subnetType: ec2.SubnetType.PUBLIC, cidrMask: 24, mapPublicIpOnLaunch: false },
        // /19 = 8,187개 IP. awsvpc 모드는 태스크마다 ENI(=IP)를 하나씩 쓰므로
        // 대규모 스케일아웃에서는 서브넷 크기가 곧 최대 태스크 수의 상한이 됩니다. (Lab 06)
        {
          name: 'app',
          subnetType: config.natGateways > 0 ? ec2.SubnetType.PRIVATE_WITH_EGRESS : ec2.SubnetType.PRIVATE_ISOLATED,
          cidrMask: 19,
        },
      ],
      flowLogs: {
        all: { destination: ec2.FlowLogDestination.toS3(flowLogBucket), trafficType: ec2.FlowLogTrafficType.ALL },
      },
    });

    this.endpointSg = new ec2.SecurityGroup(this, 'EndpointSg', {
      vpc: this.vpc,
      description: 'Interface VPC endpoints - HTTPS from VPC only',
      allowAllOutbound: false,
    });
    this.endpointSg.addIngressRule(ec2.Peer.ipv4(this.vpc.vpcCidrBlock), ec2.Port.tcp(443), 'HTTPS from VPC');

    const appSubnets: ec2.SubnetSelection = { subnetGroupName: 'app' };
    this.vpc.addGatewayEndpoint('S3', { service: ec2.GatewayVpcEndpointAwsService.S3, subnets: [appSubnets] });
    const interfaceEndpoints: Record<string, ec2.InterfaceVpcEndpointAwsService> = {
      EcrApi: ec2.InterfaceVpcEndpointAwsService.ECR,
      EcrDkr: ec2.InterfaceVpcEndpointAwsService.ECR_DOCKER,
      Logs: ec2.InterfaceVpcEndpointAwsService.CLOUDWATCH_LOGS,
      Monitoring: ec2.InterfaceVpcEndpointAwsService.CLOUDWATCH_MONITORING,
      Sts: ec2.InterfaceVpcEndpointAwsService.STS,
      SecretsManager: ec2.InterfaceVpcEndpointAwsService.SECRETS_MANAGER,
      Kms: ec2.InterfaceVpcEndpointAwsService.KMS,
      // 아래 두 개는 ECS Exec(break-glass) 및 FIS 용. 평상시에는 IAM 으로 사용 자체를 막습니다(Lab 03).
      Ssm: ec2.InterfaceVpcEndpointAwsService.SSM,
      SsmMessages: ec2.InterfaceVpcEndpointAwsService.SSM_MESSAGES,
    };
    for (const [name, service] of Object.entries(interfaceEndpoints)) {
      this.vpc.addInterfaceEndpoint(name, {
        service,
        subnets: appSubnets,
        securityGroups: [this.endpointSg],
        privateDnsEnabled: true,
      });
    }

    // ------------------------------------------------------------------ Logs
    this.execAuditLogGroup = new logs.LogGroup(this, 'ExecAuditLogs', {
      logGroupName: `/${p}/ecs-exec-audit`,
      encryptionKey: this.key,
      retention: logs.RetentionDays.ONE_YEAR,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    // ------------------------------------------------------------------ ECR
    this.appRepo = new ecr.Repository(this, 'AppRepo', {
      repositoryName: `${p}/app`,
      // 태그 덮어쓰기 금지: "v1" 이 가리키는 이미지가 바뀌는 공급망 공격/실수를 원천 차단
      imageTagMutability: ecr.TagMutability.IMMUTABLE,
      encryption: ecr.RepositoryEncryption.KMS,
      encryptionKey: this.key,
      imageScanOnPush: true,
      emptyOnDelete: true,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      lifecycleRules: [
        { description: 'expire untagged', tagStatus: ecr.TagStatus.UNTAGGED, maxImageAge: cdk.Duration.days(7), rulePriority: 1 },
        { description: 'keep last 50', tagStatus: ecr.TagStatus.ANY, maxImageCount: 50, rulePriority: 2 },
      ],
    });

    // ------------------------------------------------------------------ ECS cluster
    this.cluster = new ecs.Cluster(this, 'Cluster', {
      clusterName,
      vpc: this.vpc,
      containerInsightsV2: ecs.ContainerInsights.ENHANCED,
      enableFargateCapacityProviders: true,
      defaultCloudMapNamespace: {
        name: `${p}.internal`, // Service Connect 용 Cloud Map HTTP 네임스페이스 (DNS 레코드 없이 API 로만 디스커버리)
        type: sd.NamespaceType.HTTP,
        useForServiceConnect: true,
      },
      // ECS Exec 를 "누군가 쓰게 되더라도" 세션 전체가 KMS 로 암호화되고 CloudWatch 에 남도록 강제
      executeCommandConfiguration: {
        kmsKey: this.key,
        logging: ecs.ExecuteCommandLogging.OVERRIDE,
        logConfiguration: {
          cloudWatchLogGroup: this.execAuditLogGroup,
          cloudWatchEncryptionEnabled: true,
        },
      },
      managedStorageConfiguration: {
        fargateEphemeralStorageKmsKey: this.key,
      },
    });
    this.namespace = this.cluster.defaultCloudMapNamespace as sd.HttpNamespace;

    if (config.managedInstances) {
      // Lab 10 - ECS Managed Instances: AWS 가 EC2 수명주기/패치를 관리, 인스턴스 타입은 고객이 선택
      const miSg = new ec2.SecurityGroup(this, 'ManagedInstancesSg', {
        vpc: this.vpc,
        description: 'ECS Managed Instances',
        allowAllOutbound: true,
      });
      this.managedInstancesProvider = new ecs.ManagedInstancesCapacityProvider(this, 'ManagedInstances', {
        capacityProviderName: `${p}-managed-instances`,
        subnets: this.vpc.selectSubnets(appSubnets).subnets,
        securityGroups: [miSg],
        instanceRequirements: {
          vCpuCountMin: 2,
          vCpuCountMax: 8,
          memoryMin: cdk.Size.gibibytes(4),
          cpuManufacturers: [ec2.CpuManufacturer.AWS],
        },
      });
      this.cluster.addManagedInstancesCapacityProvider(this.managedInstancesProvider);
    }

    // ------------------------------------------------------------------ ALB
    const albLogBucket = new s3.Bucket(this, 'AlbLogBucket', {
      encryption: s3.BucketEncryption.S3_MANAGED,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      enforceSSL: true,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
      lifecycleRules: [{ expiration: cdk.Duration.days(30) }],
    });

    this.albSg = new ec2.SecurityGroup(this, 'AlbSg', {
      vpc: this.vpc,
      description: 'Public ALB',
      allowAllOutbound: false,
    });
    this.albSg.addIngressRule(ec2.Peer.anyIpv4(), ec2.Port.tcp(80), 'production listener');
    // 테스트 리스너는 사내 대역만 허용하는 것이 원칙. 워크샵에서는 실습자 IP 를 context 로 받습니다.
    const testCidr = String(this.node.tryGetContext('testListenerCidr') ?? '0.0.0.0/0');
    this.albSg.addIngressRule(ec2.Peer.ipv4(testCidr), ec2.Port.tcp(8080), 'test listener (blue/green)');

    this.alb = new elbv2.ApplicationLoadBalancer(this, 'Alb', {
      loadBalancerName: `${p}-alb`,
      vpc: this.vpc,
      internetFacing: true,
      securityGroup: this.albSg,
      vpcSubnets: { subnetGroupName: 'public' },
      dropInvalidHeaderFields: true,
      // 앱의 keep-alive(75s) 보다 짧게 유지해야 502 가 나지 않습니다 (Lab 06)
      idleTimeout: cdk.Duration.seconds(60),
      http2Enabled: true,
      desyncMitigationMode: elbv2.DesyncMitigationMode.STRICTEST,
      xffHeaderProcessingMode: elbv2.XffHeaderProcessingMode.APPEND,
      crossZoneEnabled: true,
    });
    this.alb.logAccessLogs(albLogBucket, 'alb');

    this.prodListener = this.alb.addListener('Prod', {
      port: 80,
      protocol: elbv2.ApplicationProtocol.HTTP,
      open: false,
      defaultAction: elbv2.ListenerAction.fixedResponse(404, { contentType: 'text/plain', messageBody: 'no route' }),
    });
    this.testListener = this.alb.addListener('Test', {
      port: 8080,
      protocol: elbv2.ApplicationProtocol.HTTP,
      open: false,
      defaultAction: elbv2.ListenerAction.fixedResponse(404, { contentType: 'text/plain', messageBody: 'no route' }),
    });

    // ------------------------------------------------------------------ Outputs
    new cdk.CfnOutput(this, 'AlbUrl', { value: `http://${this.alb.loadBalancerDnsName}` });
    new cdk.CfnOutput(this, 'AlbTestUrl', { value: `http://${this.alb.loadBalancerDnsName}:8080` });
    new cdk.CfnOutput(this, 'AppRepoUri', { value: this.appRepo.repositoryUri });
    new cdk.CfnOutput(this, 'ClusterName', { value: this.cluster.clusterName });
    new cdk.CfnOutput(this, 'KmsKeyArn', { value: this.key.keyArn });
  }
}

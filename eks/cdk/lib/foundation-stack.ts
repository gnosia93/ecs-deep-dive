import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecr from 'aws-cdk-lib/aws-ecr';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as kms from 'aws-cdk-lib/aws-kms';
import * as logs from 'aws-cdk-lib/aws-logs';
import { Construct } from 'constructs';
import { EksWorkshopConfig } from './config';

export interface FoundationStackProps extends cdk.StackProps {
  readonly config: EksWorkshopConfig;
}

/** CloudWatch Logs 가 받는 보관 일수만 허용 (잘못 넣으면 배포 중간에 실패하므로 합성 시점에 막는다) */
export function retention(days: number): logs.RetentionDays {
  const allowed = Object.values(logs.RetentionDays).filter((v) => typeof v === 'number') as number[];
  if (!allowed.includes(days)) throw new Error(`logRetentionDays=${days} 는 CloudWatch Logs 가 지원하지 않는 값입니다: ${allowed.join(',')}`);
  return days as logs.RetentionDays;
}

/**
 * Lab 00 - 공통 기반 (ECS 워크샵의 FoundationStack 과 같은 역할)
 *
 *  - 3AZ VPC, NAT 없음. 노드·파드가 쓰는 AWS API 는 VPC 엔드포인트로만 나간다.
 *    EKS Auto Mode 노드는 eks, ec2, ecr, s3, sts, elasticloadbalancing, logs 엔드포인트가 필요하고,
 *    Pod Identity 는 eks-auth 엔드포인트가 필요하다. 하나라도 빠지면 노드가 클러스터에 붙지 못한다.
 *  - 서브넷 태그: Auto Mode 의 로드 밸런서 컨트롤러가 ALB 를 둘 서브넷을 이 태그로 찾는다.
 *  - 고객 관리형 KMS 키 하나: 쿠버네티스 Secret 봉투 암호화, 로그, ECR
 *  - ECR: 앱 리포지토리(IMMUTABLE, KMS, push 시 스캔)
 */
export class FoundationStack extends cdk.Stack {
  public readonly vpc: ec2.Vpc;
  public readonly key: kms.Key;
  public readonly appRepo: ecr.Repository;
  public readonly clusterName: string;

  constructor(scope: Construct, id: string, props: FoundationStackProps) {
    super(scope, id, props);
    const { config } = props;
    const p = config.prefix;
    this.clusterName = `${p}-cluster`;

    this.key = new kms.Key(this, 'WorkshopKey', {
      alias: `alias/${p}-workshop`,
      description: 'EKS deep dive: Kubernetes secrets envelope encryption, CloudWatch Logs, ECR',
      enableKeyRotation: true,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      pendingWindow: cdk.Duration.days(7),
    });
    this.key.addToResourcePolicy(new iam.PolicyStatement({
      sid: 'AllowCloudWatchLogs',
      principals: [new iam.ServicePrincipal(`logs.${this.region}.amazonaws.com`)],
      actions: ['kms:Encrypt*', 'kms:Decrypt*', 'kms:ReEncrypt*', 'kms:GenerateDataKey*', 'kms:Describe*'],
      resources: ['*'],
      conditions: {
        ArnLike: { 'kms:EncryptionContext:aws:logs:arn': `arn:${this.partition}:logs:${this.region}:${this.account}:log-group:*` },
      },
    }));
    this.key.addToResourcePolicy(new iam.PolicyStatement({
      sid: 'AllowEventBridgeAndCloudWatchToEncryptedSns',
      principals: [new iam.ServicePrincipal('events.amazonaws.com'), new iam.ServicePrincipal('cloudwatch.amazonaws.com')],
      actions: ['kms:GenerateDataKey*', 'kms:Decrypt'],
      resources: ['*'],
      conditions: { StringEquals: { 'aws:SourceAccount': this.account } },
    }));

    // ------------------------------------------------------------------ VPC
    const flowLogGroup = new logs.LogGroup(this, 'FlowLogs', {
      logGroupName: `/${p}/vpc-flow`,
      retention: retention(config.logRetentionDays),
      encryptionKey: this.key,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });
    this.vpc = new ec2.Vpc(this, 'Vpc', {
      ipAddresses: ec2.IpAddresses.cidr('10.40.0.0/16'),
      maxAzs: 3,
      natGateways: config.natGateways,
      subnetConfiguration: [
        { name: 'public', subnetType: ec2.SubnetType.PUBLIC, cidrMask: 24, mapPublicIpOnLaunch: false },
        // 파드도 VPC IP 를 받으므로(VPC CNI) 넉넉하게 /19
        {
          name: 'private',
          subnetType: config.natGateways > 0 ? ec2.SubnetType.PRIVATE_WITH_EGRESS : ec2.SubnetType.PRIVATE_ISOLATED,
          cidrMask: 19,
        },
      ],
      flowLogs: { all: { destination: ec2.FlowLogDestination.toCloudWatchLogs(flowLogGroup), trafficType: ec2.FlowLogTrafficType.ALL } },
    });
    for (const s of this.vpc.publicSubnets) cdk.Tags.of(s).add('kubernetes.io/role/elb', '1');
    for (const s of this.vpc.isolatedSubnets.concat(this.vpc.privateSubnets)) cdk.Tags.of(s).add('kubernetes.io/role/internal-elb', '1');

    this.vpc.addGatewayEndpoint('S3', { service: ec2.GatewayVpcEndpointAwsService.S3 });
    const endpointSg = new ec2.SecurityGroup(this, 'EndpointSg', {
      vpc: this.vpc, description: 'Interface endpoints - HTTPS from VPC only', allowAllOutbound: false,
    });
    endpointSg.addIngressRule(ec2.Peer.ipv4(this.vpc.vpcCidrBlock), ec2.Port.tcp(443), 'HTTPS from VPC');
    const S = ec2.InterfaceVpcEndpointAwsService;
    const endpoints: Record<string, ec2.InterfaceVpcEndpointAwsService> = {
      Eks: S.EKS, EksAuth: S.EKS_AUTH, Ec2: S.EC2, Sts: S.STS,
      EcrApi: S.ECR, EcrDkr: S.ECR_DOCKER, Elb: S.ELASTIC_LOAD_BALANCING,
      Logs: S.CLOUDWATCH_LOGS, Monitoring: S.CLOUDWATCH_MONITORING, Kms: S.KMS, Secrets: S.SECRETS_MANAGER,
    };
    for (const [name, service] of Object.entries(endpoints)) {
      this.vpc.addInterfaceEndpoint(name, { service, securityGroups: [endpointSg], privateDnsEnabled: true });
    }

    // ------------------------------------------------------------------ ECR
    this.appRepo = new ecr.Repository(this, 'AppRepo', {
      repositoryName: `${p}/app`,
      imageTagMutability: ecr.TagMutability.IMMUTABLE,
      imageScanOnPush: true,
      encryption: ecr.RepositoryEncryption.KMS,
      encryptionKey: this.key,
      emptyOnDelete: true,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      lifecycleRules: [{ maxImageCount: 20, description: 'keep last 20' }],
    });

    new cdk.CfnOutput(this, 'VpcId', { value: this.vpc.vpcId });
    new cdk.CfnOutput(this, 'AppRepoUri', { value: this.appRepo.repositoryUri });
  }
}

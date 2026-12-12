import * as cdk from 'aws-cdk-lib';
import * as codebuild from 'aws-cdk-lib/aws-codebuild';
import * as ecr from 'aws-cdk-lib/aws-ecr';
import * as events from 'aws-cdk-lib/aws-events';
import * as targets from 'aws-cdk-lib/aws-events-targets';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as signer from 'aws-cdk-lib/aws-signer';
import { Construct } from 'constructs';
import { WorkshopConfig } from './config';
import { FoundationStack } from './foundation-stack';
import { allowKey } from './util/kms';

export interface SupplyChainStackProps extends cdk.StackProps {
  readonly config: WorkshopConfig;
  readonly foundation: FoundationStack;
}

/**
 * Lab 04 - 망분리형 이미지 반입 파이프라인 (ISMS-P 2.6.7 / 금융권 망분리 대체 통제)
 *
 *   public.ecr.aws ──(pull through cache)──▶ ingest/*   ← 인터넷과 맞닿는 유일한 지점
 *                                               │ scan on push
 *                                               ▼
 *                                     EventBridge "scan complete"
 *                                               │
 *                                               ▼
 *                         CodeBuild 승격기: 취약점 기준 판정 → crane copy (멀티아키 인덱스 그대로)
 *                                               │                       │
 *                                               ▼                       ▼
 *                                     approved/*  (IMMUTABLE, KMS)   반입 승인 기록 (S3, JSON)
 *                                               │
 *                       워크로드 실행 역할은 approved/* 와 자기 앱 리포지토리만 pull 가능
 *
 * 실제 금융권 구성에서는 ingest 와 approved 를 "다른 계정"으로 나누고 ECR 계정 간 복제를 씁니다.
 * 워크샵은 한 계정 안에서 리포지토리 접두사로 같은 구조를 재현합니다.
 */
export class SupplyChainStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props: SupplyChainStackProps) {
    super(scope, id, props);
    const { config: c, foundation: f } = props;
    const p = c.prefix;
    const ingestPrefix = 'ingest';

    // ------------------------------------------------------------ 계정 단위: 레지스트리 스캔
    const scanType = String(this.node.tryGetContext('registryScanType') ?? 'ENHANCED').toUpperCase();
    if (c.enableRegistryScanning) {
      new ecr.CfnRegistryScanningConfiguration(this, 'RegistryScanning', {
        scanType, // ENHANCED = Amazon Inspector (OS + 언어 패키지, 지속 재스캔) / BASIC = Clair 계열 OS 스캔
        rules: [{
          scanFrequency: scanType === 'ENHANCED' ? 'CONTINUOUS_SCAN' : 'SCAN_ON_PUSH',
          repositoryFilters: [
            { filter: `${ingestPrefix}/*`, filterType: 'WILDCARD' },
            { filter: 'approved/*', filterType: 'WILDCARD' },
            { filter: `${p}/*`, filterType: 'WILDCARD' },
          ],
        }],
      });
    }

    // ------------------------------------------------------------ pull through cache
    new ecr.CfnPullThroughCacheRule(this, 'EcrPublicCache', {
      ecrRepositoryPrefix: ingestPrefix,
      upstreamRegistry: 'ecr-public',
      upstreamRegistryUrl: 'public.ecr.aws',
    });
    new ecr.CfnRepositoryCreationTemplate(this, 'IngestTemplate', {
      prefix: ingestPrefix,
      description: 'Ingest zone: upstream cache. Workloads cannot pull from here.',
      appliedFor: ['PULL_THROUGH_CACHE'],
      imageTagMutability: 'MUTABLE', // upstream 의 :stable 등이 갱신되어야 하므로
      encryptionConfiguration: { encryptionType: 'AES256' },
      lifecyclePolicy: JSON.stringify({
        rules: [{ rulePriority: 1, description: 'expire cache after 30 days', selection: { tagStatus: 'any', countType: 'sinceImagePushed', countUnit: 'days', countNumber: 30 }, action: { type: 'expire' } }],
      }),
      // 주의: resourceTags 를 넣으려면 customRoleArn(ecr:TagResource 등 허용)이 필요합니다.
      // 서비스 연결 역할(AWSServiceRoleForECRTemplate)에는 태그 권한이 없어 리포지토리 생성이 AccessDenied 로 실패하고,
      // 클라이언트에는 pull 결과가 "not found" 로만 보입니다. (Lab 04 README '함정' 참고)
    });

    // ------------------------------------------------------------ 반입 승인 기록 저장소
    const approvals = new s3.Bucket(this, 'ApprovalRecords', {
      bucketName: `${p}-image-approvals-${this.account}-${this.region}`,
      versioned: true,
      encryption: s3.BucketEncryption.S3_MANAGED,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      enforceSSL: true,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
    });

    // ------------------------------------------------------------ 승격기 (CodeBuild)
    const promoter = new codebuild.Project(this, 'Promoter', {
      projectName: `${p}-image-promoter`,
      description: 'Promote ingest/* images to approved/* when scan results pass policy',
      environment: {
        buildImage: codebuild.LinuxArmBuildImage.AMAZON_LINUX_2023_STANDARD_3_0,
        computeType: codebuild.ComputeType.SMALL,
      },
      timeout: cdk.Duration.minutes(20),
      logging: { cloudWatch: { logGroup: new logs.LogGroup(this, 'PromoterLogs', { retention: logs.RetentionDays.ONE_YEAR, removalPolicy: cdk.RemovalPolicy.DESTROY }) } },
      environmentVariables: {
        MAX_CRITICAL: { value: '0' },
        MAX_HIGH: { value: String(this.node.tryGetContext('ingestMaxHigh') ?? '10') }, // 플랫폼당 HIGH 허용 개수. 기준은 보안팀과 합의해 문서화
        INGEST_PREFIX: { value: ingestPrefix },
        APPROVALS_BUCKET: { value: approvals.bucketName },
        KMS_KEY_ARN: { value: f.key.keyArn },
        CRANE_VERSION: { value: 'v0.20.6' },
        REPO: { value: '' },
        DIGEST: { value: '' },
      },
      buildSpec: codebuild.BuildSpec.fromObject({
        version: '0.2',
        phases: {
          install: {
            commands: [
              'curl -sSfL "https://github.com/google/go-containerregistry/releases/download/${CRANE_VERSION}/go-containerregistry_Linux_arm64.tar.gz" | tar -xz -C /usr/local/bin crane',
              'crane version',
            ],
          },
          build: {
            // CodeBuild 는 commands 배열의 항목마다 별도 셸을 띄웁니다.
            // if/then/fi 처럼 여러 줄에 걸친 로직은 반드시 "하나의 명령(여러 줄 문자열)"으로 넣어야 합니다.
            commands: [[
              'set -euo pipefail',
              'ACCOUNT=$(aws sts get-caller-identity --query Account --output text)',
              'REGISTRY="${ACCOUNT}.dkr.ecr.${AWS_REGION}.amazonaws.com"',
              // 이벤트 소스(Inspector)는 ARN, (Basic)은 이름을 줍니다 → 이름으로 정규화
              'REPO="${REPO##*:repository/}"',
              'echo "event: ${REPO}@${DIGEST}"',
              'case "$REPO" in "${INGEST_PREFIX}"/*) ;; *) echo "not an ingest repo, skip"; exit 0;; esac',
              'TYPES="application/vnd.oci.image.index.v1+json application/vnd.docker.distribution.manifest.list.v2+json application/vnd.oci.image.manifest.v1+json application/vnd.docker.distribution.manifest.v2+json"',
              'getm() { aws ecr batch-get-image --repository-name "$REPO" --image-ids imageDigest="$1" --accepted-media-types $TYPES --query "images[0].imageManifest" --output text; }',
              // 스캔 이벤트는 "플랫폼 manifest" 단위로 옵니다. 멀티 아키면 이를 포함하는 index 를 찾아 index 전체를 승격합니다.
              'SUBJECT="$DIGEST"',
              'for d in $(aws ecr describe-images --repository-name "$REPO" --query "imageDetails[?imageManifestMediaType==\'application/vnd.docker.distribution.manifest.list.v2+json\' || imageManifestMediaType==\'application/vnd.oci.image.index.v1+json\'].imageDigest" --output text); do',
              '  if getm "$d" | jq -e --arg x "$DIGEST" \'.manifests[] | select(.digest == $x)\' >/dev/null; then SUBJECT="$d"; fi',
              'done',
              'if [ "$SUBJECT" != "$DIGEST" ]; then',
              '  PLATFORMS=$(getm "$SUBJECT" | jq -r \'.manifests[] | select((.platform.architecture // "unknown") != "unknown") | .digest\')',
              'else PLATFORMS="$DIGEST"; fi',
              'echo "subject: ${REPO}@${SUBJECT}  platforms: $(echo $PLATFORMS | wc -w)"',
              'STATUS=COMPLETE; CRIT=0; HIGH=0',
              'for pd in $PLATFORMS; do',
              '  F=$(aws ecr describe-image-scan-findings --repository-name "$REPO" --image-id imageDigest="$pd" --output json 2>/dev/null || echo "{}")',
              '  S=$(echo "$F" | jq -r ".imageScanStatus.status // \\"NOT_SCANNED\\"")',
              '  case "$S" in COMPLETE|ACTIVE) ;; NOT_SCANNED|IN_PROGRESS|PENDING) echo "platform $pd scan=$S → 나머지 플랫폼 스캔 완료 이벤트에서 다시 판정"; exit 0;; *) STATUS="$S";; esac',
              // 플랫폼별 이미지는 각각 독립된 실행 단위 → 합계가 아니라 "가장 나쁜 플랫폼" 기준으로 판정
              '  C=$(echo "$F" | jq -r ".imageScanFindings.findingSeverityCounts.CRITICAL // 0"); [ "$C" -gt "$CRIT" ] && CRIT=$C',
              '  H=$(echo "$F" | jq -r ".imageScanFindings.findingSeverityCounts.HIGH // 0"); [ "$H" -gt "$HIGH" ] && HIGH=$H',
              'done',
              'TAG=$(aws ecr describe-images --repository-name "$REPO" --image-ids imageDigest="$SUBJECT" --query "imageDetails[0].imageTags[0]" --output text)',
              '[ "$TAG" = "None" ] && TAG=""',
              'TARGET="approved/${REPO#${INGEST_PREFIX}/}"',
              'VERDICT=APPROVED',
              'if [ "$STATUS" != "COMPLETE" ] && [ "$STATUS" != "ACTIVE" ]; then VERDICT="REJECTED_SCAN_${STATUS}"; fi',
              'if [ "$CRIT" -gt "$MAX_CRITICAL" ] || [ "$HIGH" -gt "$MAX_HIGH" ]; then VERDICT=REJECTED_VULNERABLE; fi',
              'if [ "$VERDICT" = APPROVED ]; then',
              '  aws ecr describe-repositories --repository-names "$TARGET" >/dev/null 2>&1 || aws ecr create-repository --repository-name "$TARGET" --image-tag-mutability IMMUTABLE --encryption-configuration encryptionType=KMS,kmsKey="$KMS_KEY_ARN" --image-scanning-configuration scanOnPush=true --tags Key=zone,Value=approved >/dev/null && aws ecr put-lifecycle-policy --repository-name "$TARGET" --lifecycle-policy-text \'{"rules":[{"rulePriority":1,"description":"keep last 20 approved images","selection":{"tagStatus":"any","countType":"imageCountMoreThan","countNumber":20},"action":{"type":"expire"}}]}\' >/dev/null',
              '  aws ecr get-login-password | crane auth login "$REGISTRY" -u AWS --password-stdin',
              '  DEST_TAG="${TAG:-sha256-${SUBJECT#sha256:}}"',
              // IMMUTABLE: 이미 승격된 태그면 같은 다이제스트인지 확인 (동시에 여러 플랫폼 이벤트가 와도 멱등)
              '  if EXIST=$(crane digest "${REGISTRY}/${TARGET}:${DEST_TAG}" 2>/dev/null); then',
              '    if [ "$EXIST" = "$SUBJECT" ]; then echo "already approved"; else echo "tag collision: $EXIST"; VERDICT=REJECTED_TAG_COLLISION; fi',
              '  else',
              '    crane copy "${REGISTRY}/${REPO}@${SUBJECT}" "${REGISTRY}/${TARGET}:${DEST_TAG}"',
              '  fi',
              'fi',
              'RECORD=$(jq -n --arg repo "$REPO" --arg digest "$SUBJECT" --arg tag "$TAG" --arg target "$TARGET" --arg verdict "$VERDICT" --arg crit "$CRIT" --arg high "$HIGH" --arg status "$STATUS" --arg n "$(echo $PLATFORMS | wc -w | tr -d " ")" --arg build "$CODEBUILD_BUILD_ARN" --arg at "$(date -u +%FT%TZ)" \'{at:$at, source:$repo, digest:$digest, tag:$tag, target:$target, verdict:$verdict, scan:{status:$status, platforms:($n|tonumber), critical:($crit|tonumber), high:($high|tonumber)}, approver:"policy:auto", build:$build}\')',
              'echo "$RECORD"',
              'KEY="$(date -u +%Y/%m/%d)/$(echo "$REPO" | tr / _)_${SUBJECT#sha256:}.json"',
              'echo "$RECORD" | aws s3 cp - "s3://${APPROVALS_BUCKET}/${KEY}"',
              'if [ "$VERDICT" != APPROVED ]; then echo "REJECTED: $VERDICT"; exit 1; fi',
            ].join('\n')],
          },
        },
      }),
    });
    approvals.grantPut(promoter);
    allowKey(promoter, f.key, 'kms:Encrypt', 'kms:Decrypt', 'kms:GenerateDataKey*', 'kms:DescribeKey', 'kms:CreateGrant');
    promoter.addToRolePolicy(new iam.PolicyStatement({
      actions: ['ecr:GetAuthorizationToken'],
      resources: ['*'],
    }));
    promoter.addToRolePolicy(new iam.PolicyStatement({
      sid: 'ReadIngest',
      actions: ['ecr:DescribeImageScanFindings', 'ecr:DescribeImages', 'ecr:BatchGetImage', 'ecr:GetDownloadUrlForLayer',
        'ecr:BatchCheckLayerAvailability', 'ecr:BatchImportUpstreamImage'],
      resources: [`arn:${this.partition}:ecr:${this.region}:${this.account}:repository/${ingestPrefix}/*`],
    }));
    promoter.addToRolePolicy(new iam.PolicyStatement({
      sid: 'WriteApproved',
      actions: ['ecr:CreateRepository', 'ecr:DescribeRepositories', 'ecr:TagResource', 'ecr:PutLifecyclePolicy', 'ecr:BatchGetImage', 'ecr:BatchCheckLayerAvailability',
        'ecr:GetDownloadUrlForLayer', 'ecr:InitiateLayerUpload', 'ecr:UploadLayerPart', 'ecr:CompleteLayerUpload', 'ecr:PutImage'],
      resources: [`arn:${this.partition}:ecr:${this.region}:${this.account}:repository/approved/*`],
    }));

    const toPromoter = (digestPath: string, repoPath: string) => new targets.CodeBuildProject(promoter, {
      event: events.RuleTargetInput.fromObject({
        environmentVariablesOverride: [
          { name: 'REPO', type: 'PLAINTEXT', value: events.EventField.fromPath(repoPath) },
          { name: 'DIGEST', type: 'PLAINTEXT', value: events.EventField.fromPath(digestPath) },
        ],
      }),
    });
    // Basic 스캔 완료 이벤트
    new events.Rule(this, 'BasicScanComplete', {
      ruleName: `${p}-ingest-basic-scan-complete`,
      eventPattern: {
        source: ['aws.ecr'],
        detailType: ['ECR Image Scan'],
        detail: { 'scan-status': ['COMPLETE'], 'repository-name': [{ prefix: `${ingestPrefix}/` }] },
      },
      targets: [toPromoter('$.detail.image-digest', '$.detail.repository-name')],
    });
    // Enhanced(Inspector) 최초 스캔 완료 이벤트
    new events.Rule(this, 'EnhancedScanComplete', {
      ruleName: `${p}-ingest-enhanced-scan-complete`,
      eventPattern: {
        source: ['aws.inspector2'],
        detailType: ['Inspector2 Scan'],
        detail: {
          'scan-status': ['INITIAL_SCAN_COMPLETE'],
          'repository-name': [{ wildcard: `arn:${this.partition}:ecr:${this.region}:${this.account}:repository/${ingestPrefix}/*` }],
        },
      },
      targets: [toPromoter('$.detail.image-digest', '$.detail.repository-name')],
    });

    // ------------------------------------------------------------ (선택) ECR managed signing
    if (c.enableManagedSigning) {
      const profile = new signer.SigningProfile(this, 'SigningProfile', {
        platform: signer.Platform.NOTATION_OCI_SHA384_ECDSA,
        signatureValidity: cdk.Duration.days(365),
      });
      // approved/* 와 앱 리포지토리에 push 되는 모든 이미지를 ECR 이 자동 서명 (계정 단위 설정)
      new ecr.CfnSigningConfiguration(this, 'ManagedSigning', {
        rules: [{
          signingProfileArn: profile.signingProfileArn,
          repositoryFilters: [
            { filter: 'approved/*', filterType: 'WILDCARD_MATCH' },
            { filter: `${p}/*`, filterType: 'WILDCARD_MATCH' },
          ],
        }],
      });
      new cdk.CfnOutput(this, 'SigningProfileArn', { value: profile.signingProfileArn });
    }

    new cdk.CfnOutput(this, 'IngestPrefix', { value: `${this.account}.dkr.ecr.${this.region}.amazonaws.com/${ingestPrefix}` });
    new cdk.CfnOutput(this, 'ApprovalsBucket', { value: approvals.bucketName });
    new cdk.CfnOutput(this, 'PromoterProject', { value: promoter.projectName });
  }
}

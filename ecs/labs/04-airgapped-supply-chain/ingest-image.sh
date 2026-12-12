#!/usr/bin/env bash
# Lab 04 - 외부 이미지를 "반입" 경로로 가져오기
#   1) ingest/<원본 경로> 를 pull → ECR 이 public.ecr.aws 에서 가져와 캐시 (pull through cache)
#   2) scan on push 완료 이벤트 → CodeBuild 승격기 → 기준 통과 시 approved/<원본 경로> 로 복사
#   3) 승인 기록(JSON) 이 S3 에 남음
# 사용법: ingest-image.sh aws-observability/aws-for-fluent-bit:stable
source "$(dirname "$0")/../../scripts/env.sh"
SRC="${1:-aws-observability/aws-for-fluent-bit:stable}"
INGEST="${REGISTRY}/ingest/${SRC}"
aws ecr get-login-password | docker login --username AWS --password-stdin "$REGISTRY" >/dev/null

echo "== 1. pull through cache 로 반입 (처음 pull 시 ECR 이 upstream 에서 가져와 리포지토리를 자동 생성)"
docker pull --platform linux/arm64 "$INGEST" | tail -2
REPO="ingest/${SRC%%:*}"
aws ecr describe-repositories --repository-names "$REPO" --query 'repositories[0].{name:repositoryName,mutability:imageTagMutability,created:createdAt}' --output table

echo "== 2. 스캔 완료 → 승격 빌드를 기다립니다"
for i in $(seq 1 40); do
  B=$(aws codebuild list-builds-for-project --project-name "${PREFIX}-image-promoter" --sort-order DESCENDING --query 'ids[0]' --output text)
  if [ "$B" != "None" ]; then
    S=$(aws codebuild batch-get-builds --ids "$B" --query 'builds[0].buildStatus' --output text)
    echo "  build $B → $S"; [ "$S" != "IN_PROGRESS" ] && break
  else echo "  (아직 빌드 없음: 스캔 진행 중)"; fi
  sleep 15
done

echo "== 3. 승인 영역 확인"
aws ecr describe-images --repository-name "approved/${SRC%%:*}" --query 'imageDetails[].{tags:join(`,`,imageTags||[`-`]),digest:imageDigest,pushed:imagePushedAt}' --output table || true
BUCKET=$(aws cloudformation describe-stacks --stack-name EcsDd-SupplyChain --query "Stacks[0].Outputs[?OutputKey=='ApprovalsBucket'].OutputValue" --output text)
echo "== 4. 반입 승인 기록 (ISMS-P 2.6.7 증적)"
KEY=$(aws s3api list-objects-v2 --bucket "$BUCKET" --query 'sort_by(Contents,&LastModified)[-1].Key' --output text)
aws s3 cp "s3://${BUCKET}/${KEY}" - | python3 -m json.tool

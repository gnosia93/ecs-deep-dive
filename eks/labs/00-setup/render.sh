#!/usr/bin/env bash
# 내 계정 값(레지스트리 주소, 이미지 다이제스트)을 넣은 kustomize 오버레이를 만든다.
# 저장소의 base/ 는 고치지 않는다. 결과물(k8s/overlays/workshop*)은 계정 ID 가 들어가므로 .gitignore 대상.
#
#   labs/00-setup/render.sh v1        # eksdd/app:v1 의 다이제스트로 고정
source "$(dirname "$0")/../../scripts/env.sh"
TAG="${1:?image tag required (예: v1)}"
K8S="$(cd "$(dirname "$0")/../../k8s" && pwd)"

# 태그 → 다이제스트(멀티 아키 이미지면 index 의 다이제스트). 이후로는 태그를 쓰지 않는다
DIGEST=$(aws ecr describe-images --repository-name "$PREFIX/app" --image-ids imageTag="$TAG" \
  --query 'imageDetails[0].imageDigest' --output text)
[[ "$DIGEST" == sha256:* ]] || { echo "이미지를 찾을 수 없음: $PREFIX/app:$TAG"; exit 1; }

mkdir -p "$K8S/overlays/workshop-platform" "$K8S/overlays/workshop"
cat > "$K8S/overlays/workshop-platform/kustomization.yaml" <<YAML
# render.sh 가 만든 파일 (커밋하지 않음)
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - ../../platform
patches:
  - target: { kind: ConfigMap, name: eksdd-image-policy, namespace: kube-system }
    patch: |
      - op: replace
        path: /data/registry
        value: $REGISTRY
YAML
cat > "$K8S/overlays/workshop/kustomization.yaml" <<YAML
# render.sh 가 만든 파일 (커밋하지 않음). 이미지: $PREFIX/app:$TAG
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - ../../base
  - ../../gameday
images:
  - name: 111111111111.dkr.ecr.ap-northeast-2.amazonaws.com/eksdd/app
    newName: $APP_REPO
    digest: $DIGEST
# 바뀐 이미지 주소를 APP_IMAGE 환경 변수에도 복사(앱 화면에 실행 중인 다이제스트 표시)
replacements:
  - source: { kind: Deployment, name: api, fieldPath: "spec.template.spec.containers.[name=app].image" }
    targets:
      - select: { kind: Deployment }
        fieldPaths: ["spec.template.spec.containers.[name=app].env.[name=APP_IMAGE].value"]
YAML
echo "registry=$REGISTRY"
echo "image=$APP_REPO@$DIGEST  (tag $TAG)"
echo "다음: kubectl apply -k k8s/overlays/workshop-platform && kubectl apply -k k8s/overlays/workshop"

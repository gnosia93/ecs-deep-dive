#!/usr/bin/env bash
# =============================================================================
# 승인 정책·PSA·RBAC 를 "내 노트북의 kind 클러스터"에서 먼저 시험한다 (AWS 비용 0)
#
#   ./run.sh            # kind 클러스터 생성 → 시험 → 결과표 → (KEEP=1 이 아니면) 삭제
#   CHECK_FILTERS=1 ./run.sh   # 실제 감사 로그로 ComplianceStack 의 지표 필터까지 시험(AWS CLI 필요, 리소스 생성 없음)
#
# 정책을 바꾸면 EKS 에 올리기 전에 이걸 돌린다 = 보안 통제의 "단위 테스트"(ISMS-P 2.8.3 시험과 운영 분리)
# 기존 kubeconfig 는 건드리지 않는다(별도 파일 사용).
# =============================================================================
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
K8S="$HERE/../../k8s"
NAME=eksdd-policy-test
export KUBECONFIG="${TMPDIR:-/tmp}/$NAME.kubeconfig"
PAUSE=registry.k8s.io/pause@sha256:ee6521f290b2168b6e0935a181d4cff9be1ac3f505666ef0e3c98fae8199917a
pass=0; fail=0; rows=()

for b in kind kubectl jq docker; do command -v $b >/dev/null || { echo "필요: $b"; exit 1; }; done

if ! kind get clusters 2>/dev/null | grep -qx $NAME; then
  cfg=$(mktemp); sed "s#__AUDIT_POLICY__#$HERE/audit-policy.yaml#" "$HERE/kind-cluster.yaml" > "$cfg"
  kind create cluster --name $NAME --config "$cfg" --wait 180s >/dev/null || exit 1
fi
node=$NAME-control-plane
kubectl label node $node eksdd.io/pool=shop --overwrite >/dev/null

# expect <이름> <기대: DENY|ALLOW> <명령...>
expect() {
  local name=$1 want=$2; shift 2
  local out; out=$("$@" 2>&1); local rc=$?
  local got=ALLOW
  if echo "$out" | grep -qiE "forbidden|denied|violates PodSecurity|cannot|^no$"; then got=DENY; fi
  [ $rc -ne 0 ] && [ $got = ALLOW ] && got="ERROR"
  local why; why=$(echo "$out" | grep -oE "(ValidatingAdmissionPolicy '[a-z-]+'|violates PodSecurity|cannot [a-z]+ resource \"[a-z/]+\"|is invalid)" | head -1)
  if [ "$got" = "$want" ]; then pass=$((pass+1)); mark=PASS; else fail=$((fail+1)); mark=FAIL; fi
  rows+=("$(printf '%-4s | %-34s | %-5s | %-5s | %s' $mark "$name" $want $got "$why")")
}

echo "== 정책/매니페스트 적용"
kubectl apply -k "$K8S/policies" >/dev/null
kubectl apply -k "$K8S/base" >/dev/null 2>&1
sleep 3
created=$(kubectl -n shop get pods -l app=api --no-headers 2>/dev/null | wc -l | tr -d ' ')
expect "하드닝된 Deployment 의 파드 생성" ALLOW test "$created" -ge 1

dep=$(mktemp); kubectl -n shop get deploy api -o json > "$dep"
dry() { jq "$1" "$dep" | kubectl apply --dry-run=server -f -; }
R=$(kubectl -n kube-system get cm eksdd-image-policy -o jsonpath='{.data.registry}')/eksdd/app
expect "태그 이미지(:v1)"                 DENY dry ".spec.template.spec.containers[0].image=\"$R:v1\""
expect "다른 레지스트리 이미지"           DENY dry '.spec.template.spec.containers[0].image="docker.io/library/nginx@sha256:'"$(printf 'a%.0s' $(seq 64))"'"'
expect "쓰기 가능한 루트 파일시스템"     DENY dry '.spec.template.spec.containers[0].securityContext.readOnlyRootFilesystem=false'
expect "서비스 계정 토큰 자동 마운트"     DENY dry 'del(.spec.template.spec.automountServiceAccountToken)'
expect "메모리 한도 없음"                 DENY dry 'del(.spec.template.spec.containers[0].resources.limits)'
expect "FIS 전용 서비스 계정 도용"        DENY dry '.spec.template.spec.serviceAccountName="fis-experiment"'
# PSA 는 Deployment 단계에서는 "경고"만 하고 파드를 만들 때 거부한다 → 파드로 직접 시험
pod() { jq '{apiVersion:"v1",kind:"Pod",metadata:{name:"psa-test",namespace:"shop"},spec:.spec.template.spec}' "$dep" | jq "$1" | kubectl apply --dry-run=server -f -; }
expect "root 로 실행 (PSA)"               DENY pod '.spec.securityContext.runAsUser=0 | .spec.securityContext.runAsNonRoot=false'
expect "hostPath 마운트 (PSA)"            DENY pod '.spec.volumes+=[{"name":"h","hostPath":{"path":"/"}}]'
expect "hostNetwork (PSA)"                DENY pod '.spec.hostNetwork=true'
expect "capability 추가 (PSA)"            DENY pod '.spec.containers[0].securityContext.capabilities.add=["NET_ADMIN"]'

echo "== exec 대상 파드(셸 없는 pause 이미지)"
kubectl -n kube-system patch cm eksdd-image-policy --type merge -p '{"data":{"registry":"registry.k8s.io"}}' >/dev/null
kubectl apply -f - >/dev/null <<YAML
apiVersion: v1
kind: Pod
metadata: { name: target, namespace: shop }
spec:
  automountServiceAccountToken: false
  securityContext: { runAsNonRoot: true, runAsUser: 65532, seccompProfile: { type: RuntimeDefault } }
  containers:
    - name: app
      image: $PAUSE
      resources: { requests: { cpu: 10m }, limits: { memory: 32Mi } }
      securityContext: { allowPrivilegeEscalation: false, readOnlyRootFilesystem: true, capabilities: { drop: ["ALL"] } }
YAML
kubectl -n shop wait --for=condition=Ready pod/target --timeout=120s >/dev/null
BG=(--as=alice --as-group=eksdd:breakglass); DEP=(--as=bob --as-group=eksdd:deployers)
expect "관리자 exec"                       DENY kubectl -n shop exec target -- /pause
expect "관리자 attach"                     DENY timeout 10 kubectl -n shop attach target
expect "관리자 port-forward"               DENY timeout 10 kubectl -n shop port-forward pod/target 18099:80 --pod-running-timeout=5s
expect "관리자 kubectl debug"              DENY kubectl -n shop debug target --image=$PAUSE --profile=restricted
expect "관리자 nodes/proxy"                DENY kubectl get --raw "/api/v1/nodes/$node/proxy/pods"
expect "배포 담당 exec (RBAC)"             DENY kubectl -n shop exec target "${DEP[@]}" -- /pause
expect "배포 담당 Secret 조회"             DENY kubectl -n shop get secrets "${DEP[@]}"
expect "배포 담당 NetworkPolicy 삭제"      DENY kubectl -n shop auth can-i delete networkpolicies "${DEP[@]}"
expect "배포 담당 Deployment 수정"         ALLOW kubectl -n shop auth can-i patch deployments "${DEP[@]}"
# break-glass 는 정책을 통과한다. pause 이미지에는 실행할 프로그램이 없으므로 "정책 통과 후 실행 실패"가 정상
expect "break-glass exec (정책 통과)"      ALLOW sh -c "kubectl -n shop exec target ${BG[*]} -- /nonexistent 2>&1 | grep -q 'failed to exec\|executable file not found\|no such file'"
expect "break-glass 다른 네임스페이스"    DENY kubectl -n kube-system auth can-i create pods/exec "${BG[@]}"
kubectl -n kube-system patch cm eksdd-image-policy --type merge -p '{"data":{"registry":"111111111111.dkr.ecr.ap-northeast-2.amazonaws.com"}}' >/dev/null

if [ "${CHECK_FILTERS:-0}" = 1 ]; then
  echo "== 실제 감사 로그 → CloudWatch 지표 필터 시험"
  kubectl -n shop get secret --ignore-not-found >/dev/null 2>&1
  # 인증 없는 요청 한 번
  curl -sk "$(kubectl config view --minify -o jsonpath='{.clusters[0].cluster.server}')/api/v1/namespaces" >/dev/null || true
  sleep 2
  docker exec $node cat /var/log/kubernetes/audit.log | grep -v '"stage":"RequestReceived"' > "${TMPDIR:-/tmp}/$NAME-audit.log"
  (cd "$HERE/../../cdk" && AUDIT_LOG="${TMPDIR:-/tmp}/$NAME-audit.log" npx ts-node scripts/check-audit-filters.ts) || fail=$((fail+1))
fi

echo
printf '%-4s | %-34s | %-5s | %-5s | %s\n' 결과 시험 기대 실제 근거
printf '%s\n' "${rows[@]}"
echo; echo "PASS=$pass FAIL=$fail"
[ "${KEEP:-0}" = 1 ] || kind delete cluster --name $NAME >/dev/null 2>&1
[ $fail -eq 0 ]

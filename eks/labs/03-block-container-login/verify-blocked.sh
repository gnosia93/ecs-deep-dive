#!/usr/bin/env bash
# Lab 03 - EKS 에서 "컨테이너/노드에 들어가는 모든 길"이 닫혔는지 한 번에 확인
#   BLOCKED = 닫힘(기대값)   OPEN = 열림(조치 필요)   SKIP = 확인 불가
# 클러스터 관리자 권한으로 실행한다(관리자조차 막히는지 보는 것이 목적). 사람 역할은 --as 로 흉내 낸다.
source "$(dirname "$0")/../../scripts/env.sh"
set +e
POD=$(kubectl -n $NS get pod -l app=api -o jsonpath='{.items[0].metadata.name}')
NODE=$(kubectl -n $NS get pod "$POD" -o jsonpath='{.spec.nodeName}')
[ -n "$POD" ] || { echo "shop/api 파드가 없습니다. Lab 00 을 먼저 하세요"; exit 1; }
row() { printf '%-8s | %-46s | %s\n' "$1" "$2" "$3"; }
blocked() { # 설명, 명령...
  local d=$1; shift; local out; out=$("$@" 2>&1)
  if echo "$out" | grep -qiE "forbidden|denied|cannot"; then row BLOCKED "$d" "$(echo "$out" | grep -oE "ValidatingAdmissionPolicy '[a-z-]+'|cannot [a-z]+ resource \"[a-z/]+\"" | head -1)"
  else row OPEN "$d" "$(echo "$out" | head -1 | cut -c1-80)"; fi
}
echo "대상 파드: $NS/$POD  노드: $NODE"; echo
row 결과 경로 근거
blocked "1. kubectl exec (관리자)"                 kubectl -n $NS exec "$POD" -- /app -healthcheck
blocked "2. kubectl attach (관리자)"               timeout 10 kubectl -n $NS attach "$POD"
blocked "3. kubectl port-forward (관리자)"         timeout 10 kubectl -n $NS port-forward "pod/$POD" 18080:8080 --pod-running-timeout=5s
blocked "4. kubectl debug 임시 컨테이너 (관리자)"  kubectl -n $NS debug "$POD" --image="$(kubectl -n $NS get pod "$POD" -o jsonpath='{.spec.containers[0].image}')" --profile=restricted
blocked "5. nodes/proxy 로 kubelet 호출 (관리자)"   kubectl get --raw "/api/v1/nodes/$NODE/proxy/pods"
blocked "6. kubectl exec (배포 담당 역할)"          kubectl -n $NS exec "$POD" --as=deployer-test --as-group=eksdd:deployers -- /app -healthcheck
blocked "7. Secret 조회 (배포 담당 역할)"           kubectl -n $NS get secrets --as=deployer-test --as-group=eksdd:deployers

# 8. 파드 안의 쿠버네티스 토큰: 마운트돼 있으면 컨테이너 탈취 = 클러스터 접근
tok=$(kubectl -n $NS get pod "$POD" -o json | jq '[.spec.volumes[]?.projected.sources[]? | select(.serviceAccountToken) | select(.serviceAccountToken.audience != "pods.eks.amazonaws.com")] | length')
[ "$tok" = 0 ] && row BLOCKED "8. 파드에 쿠버네티스 API 토큰 마운트" "automountServiceAccountToken=false (Pod Identity 토큰만 있음)" \
               || row OPEN "8. 파드에 쿠버네티스 API 토큰 마운트" "토큰 볼륨 $tok 개"

# 9~10. 노드: Auto Mode 노드는 SSH 키·SSM 에이전트가 없다. IMDS 는 홉 제한 1 이라 파드에서 노드 역할을 못 빌린다
IID=$(kubectl get node "$NODE" -o jsonpath='{.spec.providerID}' | awk -F/ '{print $NF}')
ssm=$(aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$IID" --query 'length(InstanceInformationList)' --output text 2>/dev/null)
[ "$ssm" = 0 ] && row BLOCKED "9. 노드 SSM 세션" "$IID 은 SSM 에 등록되지 않음" || row OPEN "9. 노드 SSM 세션" "SSM 등록됨($ssm)"
read -r key hop tokens < <(aws ec2 describe-instances --instance-ids "$IID" --query 'Reservations[0].Instances[0].[KeyName,MetadataOptions.HttpPutResponseHopLimit,MetadataOptions.HttpTokens]' --output text 2>/dev/null)
[ "$key" = None ] && row BLOCKED "10. 노드 SSH 키" "KeyName 없음" || row OPEN "10. 노드 SSH 키" "KeyName=$key"
[ "$hop" = 1 ] && [ "$tokens" = required ] && row BLOCKED "11. 파드 → IMDS(노드 역할 탈취)" "IMDSv2 필수, 홉 제한 1" \
                                          || row OPEN "11. 파드 → IMDS(노드 역할 탈취)" "hop=$hop tokens=$tokens"

# 12. aws-auth ConfigMap(옛 인증 방식) 이 없고 인증 모드가 API 전용인지
mode=$(aws eks describe-cluster --name "$CLUSTER" --query 'cluster.accessConfig.authenticationMode' --output text)
[ "$mode" = API ] && row BLOCKED "12. aws-auth ConfigMap 으로 몰래 권한 추가" "authenticationMode=API (ConfigMap 무시)" \
                  || row OPEN "12. aws-auth ConfigMap 으로 몰래 권한 추가" "authenticationMode=$mode"

# 13. API 서버 공개 주소
read -r pub cidrs < <(aws eks describe-cluster --name "$CLUSTER" --query 'cluster.resourcesVpcConfig.[endpointPublicAccess,join(`,`,publicAccessCidrs)]' --output text)
if [ "$pub" = False ]; then row BLOCKED "13. 인터넷에서 API 서버 접근" "공개 주소 꺼짐"
elif echo "$cidrs" | grep -q "0.0.0.0/0"; then row OPEN "13. 인터넷에서 API 서버 접근" "0.0.0.0/0 허용"
else row PARTIAL "13. 인터넷에서 API 서버 접근" "공개 주소 켜짐, 허용 대역 $cidrs (워크샵 편의. 운영은 꺼야 함)"; fi
echo
echo "탐지 확인: 위 시도는 감사 로그에 남고 1~2분 안에 경보가 울려야 합니다"
echo "  aws cloudwatch describe-alarms --alarm-name-prefix $PREFIX-audit- --query 'MetricAlarms[].[AlarmName,StateValue]' --output table"

# Lab 05 — 서비스 간 통신과 네트워크 분리 (EKS)

> ECS 판: [ecs/labs/05-service-networking](../../../ecs/labs/05-service-networking/README.md) — Service Connect, 보안 그룹 체인

## 배울 것

- ECS 의 "서비스마다 보안 그룹" ↔ EKS 의 **NetworkPolicy**
- Auto Mode 에서 네트워크 정책을 켜는 법(기본 꺼짐)과 이벤트 로그
- 기본 거부(default deny) 뒤에 꼭 열어야 하는 길: DNS, VPC 엔드포인트, **Pod Identity 에이전트**
- 같은 AZ 우선 라우팅(`trafficDistribution`)

## 1. 대응표

| | ECS | EKS |
|---|---|---|
| east-west 통제 단위 | 태스크 ENI 의 보안 그룹 | 파드 라벨 기준 NetworkPolicy (VPC CNI 가 eBPF 로 노드에서 강제) |
| 기본값 | 보안 그룹은 기본 거부 | **NetworkPolicy 는 기본 허용**. 네임스페이스마다 default-deny 를 넣어야 거부가 된다 |
| 서비스 디스커버리 | Service Connect(Cloud Map + Envoy) | Service + CoreDNS(`backend.shop.svc.cluster.local`) |
| 재시도·이상치 제거 | Service Connect Envoy | 기본 없음. 필요하면 서비스 메시(Istio 등) 또는 VPC Lattice |
| 같은 AZ 우선 | 없음 | `trafficDistribution: PreferSameZone` |
| 증적 | SG 규칙 덤프 | NetworkPolicy 덤프 + **허용/거부 이벤트 로그**(NodeClass `networkPolicyEventLogs`) |

## 2. 켜기: 두 군데를 다 켜야 한다

```yaml
# k8s/platform/nodepool.yaml
kind: ConfigMap                     # 1) 네트워크 정책 컨트롤러 켜기 (Auto Mode 기본 꺼짐)
metadata: { name: amazon-vpc-cni, namespace: kube-system }
data: { enable-network-policy-controller: "true" }
---
kind: NodeClass                     # 2) 노드에서 강제 + 이벤트 로그
spec:
  networkPolicy: DefaultAllow
  networkPolicyEventLogs: Enabled
```

> **함정**: ConfigMap 을 빼먹으면 NetworkPolicy 오브젝트는 만들어지지만 **아무 효과가 없습니다.** 에러도 없습니다. 반드시 "막혀야 할 연결이 막히는지"를 직접 시험하세요.

## 3. 열어야 하는 길 (k8s/base/networkpolicies.yaml)

| 정책 | 방향 | 왜 |
|---|---|---|
| `default-deny` | 전부 | 기본 거부 |
| `allow-dns` | 나가는 53 | 이름 풀이 |
| `api` 들어오는 8080 ← VPC 대역 | 들어옴 | ALB(target-type ip)가 VPC 안 IP 에서 들어온다 |
| `api` → `backend` 8080 | 나감 | 서비스 호출 |
| `api` → VPC 대역 443 | 나감 | VPC 엔드포인트(Secrets Manager, STS…) |
| `api` → `169.254.170.23:80` | 나감 | **Pod Identity 에이전트**. 빠뜨리면 AWS 자격 증명을 못 받는다 |
| `backend` 들어오는 8080 ← `api` 파드 | 들어옴 | api 만 backend 를 부를 수 있다 |

## 4. 실습: 정책이 "정말" 강제되는지 확인

distroless 앱에는 curl 이 없고 exec 도 막혀 있으므로, **앱 자신의 `/api/chain`(api → backend 호출)** 으로 시험합니다.

```bash
URL=$(ingress_url)
curl -s $URL/api/chain | jq '.upstream.status'            # 1) 200: api → backend 허용

# 2) backend 정책을 "아무도 못 들어오게" 바꾼다
kubectl -n shop patch networkpolicy backend --type json \
  -p '[{"op":"replace","path":"/spec/ingress/0/from/0/podSelector/matchLabels/app","value":"nobody"}]'
sleep 5
curl -s -m 10 -w ' http=%{http_code}\n' $URL/api/chain     # 3) 아직 200 일 수 있다 — 이미 열린 연결은 끊지 않는다(아래)
kubectl -n shop rollout restart deploy/backend && kubectl -n shop rollout status deploy/backend
curl -s -m 10 -w ' http=%{http_code}\n' $URL/api/chain     #    502 + upstream_error "context deadline exceeded": 새 연결은 막힌다

kubectl apply -k k8s/overlays/workshop                    # 4) 원래대로
curl -s $URL/api/chain | jq '.upstream.status'            #    다시 200
```

실측(2026-12-12): 평소 200·7ms → 차단 시 **502, 5초 시간 초과** → 되돌리면 200.

> **재배포(2026-12-12 저녁)에서 찾은 것 — NetworkPolicy 는 새 연결만 막는다.** 정책을 `nobody` 로 바꾼 뒤 20초, 60초가 지나도 계속 200 이었습니다. api 가 backend 와 이미 맺어 둔 연결(HTTP keep-alive)은 정책이 바뀌어도 유지되기 때문입니다. backend 를 재시작해 연결을 새로 맺게 하자 바로 502 가 났습니다. 처음 실배포에서 5초 만에 막힌 것은 마침 연결이 새로 맺어졌기 때문으로 보입니다.
>
> ![NetworkPolicy 는 새 연결만 막는다](../../docs/images/terminal-networkpolicy-test.png)
>
> 사고 대응에서 "이 파드를 격리"할 때 정책만 바꾸면 **공격자가 이미 맺은 연결은 살아 있습니다.** 정책 변경 후 해당 파드를 재시작(또는 노드를 격리)해야 끝납니다.

재시작 후에도 200 이 나오면 네트워크 정책 기능이 꺼진 것입니다(아래 함정 1).

ISMS-P 2.6.1 증적: `kubectl get networkpolicy -A -o yaml` + 위 시험 결과(날짜 포함) + 네트워크 정책 이벤트 로그. 이벤트 로그는 노드의 네트워크 정책 에이전트가 남기며, CloudWatch 로 보내려면 CloudWatch Observability 애드온의 Fluent Bit 설정에 해당 로그 경로를 추가합니다.

## 5. 함정 모음

| 증상 | 원인 |
|---|---|
| 정책을 넣었는데 다 통한다 | `amazon-vpc-cni` ConfigMap 누락 |
| **(실측)** 정책을 바꿨는데 한동안 계속 통한다 | 이미 맺은 연결(keep-alive)은 유지. 새 연결로 시험하거나 파드 재시작 |
| 정책을 넣자 앱이 AWS API 에서 `NoCredentialProviders` | Pod Identity 에이전트(169.254.170.23:80) 이그레스 누락 |
| 정책을 넣자 이름 풀이가 안 됨 | DNS 이그레스 누락 |
| backend readiness 가 실패 | kubelet 상태 확인은 노드에서 오는 트래픽. VPC CNI 네트워크 정책은 노드발 트래픽을 허용하지만, 다른 CNI 를 쓰면 노드 대역을 열어야 할 수 있다 |

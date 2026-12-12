# Lab 08 — 관측성과 접속기록 (EKS)

> ECS 판: [ecs/labs/08-observability](../../../ecs/labs/08-observability/README.md) — Container Insights enhanced, awslogs, FireLens

## 1. 로그가 세 종류로 늘어난다

| 로그 | 어디에 | 누가 만든다 | ISMS-P |
|---|---|---|---|
| AWS API 호출 | CloudTrail | AWS (계정 추적) | 2.9.4 |
| **쿠버네티스 API 호출(감사 로그)** | `/aws/eks/eksdd-cluster/cluster` (`kube-apiserver-audit-*` 스트림) | EKS 컨트롤 플레인 (ClusterStack 이 5종 모두 켬) | 2.9.4, 2.5.6 |
| 앱 표준 출력(접근 로그) | `/aws/containerinsights/eksdd-cluster/application` | **내가 설치한 수집기**(CloudWatch Observability 애드온의 Fluent Bit) | 2.9.4 |

ECS 는 `awslogs` 드라이버가 기본이라 앱 로그 수집을 따로 설계할 일이 거의 없었습니다. EKS 는 **수집기를 깔지 않으면 앱 로그가 노드에만 있다가 노드 교체(최대 21일)와 함께 사라집니다.** 접속기록 보존 의무(1년 이상)를 생각하면 치명적입니다.

## 2. 로그 그룹을 먼저 만드는 이유

EKS 와 Fluent Bit 는 로그 그룹이 없으면 **암호화 없이, 영구 보관**으로 직접 만듭니다. ClusterStack 은 다섯 개 로그 그룹을 먼저 KMS·보관 기간과 함께 만들고, 클러스터와 애드온이 그 뒤에 생기도록 의존 관계를 걸었습니다(`test/workshop.test.ts` 가 이 순서를 검사).

## 3. 실습

```bash
# 앱 접근 로그 (JSON 이 log_processed 아래로 풀려 있다)
aws logs tail /aws/containerinsights/$CLUSTER/application --since 5m --format short --filter-pattern '{ $.kubernetes.namespace_name = "shop" && $.log_processed.msg = "access" }' | head
```

Logs Insights — 접속기록(누가, 언제, 어디서, 무엇을):

```
fields @timestamp, log_processed.user, log_processed.client_ip, log_processed.method, log_processed.path, log_processed.status, kubernetes.pod_name
| filter kubernetes.namespace_name = "shop" and log_processed.msg = "access"
| sort @timestamp desc | limit 50
```

쿠버네티스 감사 로그 — 누가 무엇을 바꿨나:

```
fields @timestamp, user.username, verb, objectRef.resource, objectRef.namespace, objectRef.name, responseStatus.code
| filter @logStream like /kube-apiserver-audit/ and verb in ["create","update","patch","delete"] and user.username not like /^system:/
| sort @timestamp desc
```

## 4. 함정

| 증상 | 원인 |
|---|---|
| 감사 로그에 요청 본문이 없다 | EKS 감사 정책은 대부분 `Metadata` 수준. Secret 내용이 로그에 남지 않는 것은 오히려 장점 |
| 감사 로그 비용이 크다 | 컨트롤러들의 watch/list 가 대부분. 보관은 1년 유지하되 Logs Insights 쿼리 범위를 좁히고, 장기 보관은 S3 내보내기 + Object Lock(ECS Lab 11 의 감사 버킷 패턴) |
| 앱 로그 그룹이 비어 있다 | CloudWatch Observability 애드온의 Pod Identity 연결 누락, 또는 NAT 없는 VPC 에 `logs` 엔드포인트 누락 |

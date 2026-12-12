# Lab 05 — 서비스 간 통신: Service Connect 내부와 east-west 통제

**목표**
- Service Connect 가 태스크 안에 무엇을 주입하고 트래픽을 어떻게 가로채는지 이해합니다.
- 서비스 간 통신을 **보안 그룹 참조**로 최소화합니다. Kubernetes NetworkPolicy 의 "기본 차단"에 해당합니다.
- Service Connect, ALB/NLB 내부 로드밸런서, Cloud Map DNS, VPC Lattice 중 무엇을 언제 쓰는지 판단할 수 있게 됩니다.

**소요**: 30분 · **스택**: `EcsDd-Service`

---

## 1. Service Connect 내부 구조

```
 api 태스크                                                     backend 태스크
 ┌──────────────────────────────┐                              ┌──────────────────────────────┐
 │ app → http://backend:8080 ───┼─▶ Envoy(ecs-service-connect) ─┼──▶ Envoy ──▶ app :8080        │
 │       (/etc/hosts 에 127.255.0.x 로 등록)                    │   (헬스·outlier 감지, 재시도)   │
 └──────────────────────────────┘                              └──────────────────────────────┘
          ▲  엔드포인트 목록은 Cloud Map(HTTP 네임스페이스, DNS 아님) → ECS 가 프록시에 직접 push
```

| 동작 | 의미 |
|---|---|
| 클라이언트 쪽 `backend` 이름 해석 | ECS 가 태스크의 `/etc/hosts` 에 루프백 주소를 넣고, 같은 태스크의 Envoy 가 받습니다. **DNS TTL·캐시 문제가 없습니다** |
| 엔드포인트 갱신 | 태스크가 뜨고 내려갈 때 ECS 가 프록시 설정을 바로 갱신합니다. Cloud Map DNS 를 쓸 때처럼 "내려간 태스크 IP 로 계속 보내는" 문제가 줄어듭니다 |
| outlier detection / 재시도 | 5xx 를 연속으로 내는 엔드포인트를 잠시 빼고, 멱등 요청은 재시도합니다. Lab 09 에서 backend 태스크 50% 를 종료해도 api 오류가 거의 없는 이유입니다 |
| 타임아웃 | Construct 에서 `idleTimeout 90s`, `perRequestTimeout 15s` 를 설정했습니다. 기본값(요청 타임아웃 15s)이 긴 요청보다 짧으면 504 가 납니다 |
| 지표 | 프록시가 `AWS/ECS` 네임스페이스에 서비스 단위 요청 수, 지연, 4xx/5xx 를 냅니다. 앱을 고치지 않아도 서비스 간 RED 지표를 얻습니다 |
| 리소스 | 프록시 컨테이너는 태스크의 CPU/메모리를 나눠 씁니다. 작은 태스크(0.25 vCPU)에서는 비중이 커집니다 |

### TLS
`-c enableServiceConnectTls=true` 로 켜면 AWS Private CA 가 발급하는 짧은 수명 인증서로 프록시 사이를 TLS 로 암호화합니다. 인증서 교체는 ECS 가 자동으로 합니다. Private CA 비용이 발생하므로 기본값은 끔입니다. 금융권처럼 **내부 구간 암호화**가 요구되는 경우의 표준 답입니다(ISMS-P 2.7.1).

## 2. east-west 를 보안 그룹으로 통제

```ts
// cdk/lib/service-stack.ts
this.backend.securityGroup.addIngressRule(this.api.securityGroup, ec2.Port.tcp(8080), 'api to backend only');
this.api.securityGroup.addIngressRule(f.albSg, ec2.Port.tcp(8080), 'ALB to api');
```
- awsvpc 모드에서는 **태스크마다 ENI 와 보안 그룹**이 있습니다. "IP 가 계속 바뀌어서 DB 접근 IP 통제가 깨진다"는 Kubernetes 의 문제가 ECS 에서는 **SG 참조**(IP 대신 SG ID)로 해결됩니다(ISMS-P 2.6.4).
- 태스크 SG 의 egress 도 기본 전체 허용(`allowAllOutbound`)이 아니라 VPC 443(엔드포인트), S3 프리픽스, VPC 8080 만 엽니다.
- Flow Logs(Lab 00)에 거부된 연결이 `REJECT` 로 남습니다. 이것이 "차단 로그" 증적입니다.

## 3. 실습

### 3.1 호출 경로 확인
```bash
source scripts/env.sh
labs/05-service-networking/test-east-west.sh
```
```
3f9a1c2e → 8b1d07aa ap-northeast-2b 3ms
3f9a1c2e → c41e9f02 ap-northeast-2a 2ms
...
== Service Connect 가 만든 Cloud Map 서비스와 엔드포인트
backend
== Service Connect 프록시 지표
ActiveConnectionCount NewConnectionCount ProcessedBytes RequestCount TargetResponseTime HTTPCode_Target_5XX_Count ...
```
api 태스크 하나가 여러 backend 태스크(여러 AZ)로 고르게 분산되는지 확인합니다.

### 3.2 차단 확인 (기본 차단)
backend 로 가는 경로는 api SG 로만 열려 있습니다. ALB 나 다른 SG 에서 backend 로 직접 가는 연결은 막혀야 합니다.
```bash
# backend SG 의 인바운드 규칙: 소스가 api SG 하나뿐인지
SG=$(aws ecs describe-services --cluster $CLUSTER --services $BACKEND_SERVICE --query 'services[0].networkConfiguration.awsvpcConfiguration.securityGroups[0]' --output text)
aws ec2 describe-security-groups --group-ids $SG --query 'SecurityGroups[0].IpPermissions'
```

### 3.3 (선택) TLS 켜기
```bash
cd cdk && npx cdk deploy EcsDd-Service -c enableServiceConnectTls=true --require-approval never
```
TLS 를 켜려면 Construct 에 `serviceConnectTls: { awsPcaAuthorityArn, kmsKey, role }` 를 넘겨야 합니다. 이 워크샵 코드에서는 PCA 를 미리 만들어 ARN 을 context 로 넘기는 구조로 확장하세요. PCA 는 짧은 수명 모드를 쓰면 비용을 줄일 수 있습니다.

## 4. 어떤 방식을 언제 쓰나

| 방식 | 장점 | 한계 | 적합한 경우 |
|---|---|---|---|
| **Service Connect** | 코드 수정 없음, 재시도·outlier·지표, TLS 자동 교체 | 같은 네임스페이스의 ECS 서비스끼리, 프록시 리소스 | ECS 서비스끼리 주로 통신하는 대부분의 경우 |
| 내부 ALB | L7 라우팅, WAF, 이미 익숙함 | 홉 하나 추가, 비용, **서비스당 타깃 그룹 5개 한도** | 외부에서도 들어오는 API, 경로 기반 라우팅 |
| 내부 NLB | L4, 고정 IP, PrivateLink 노출 | 타깃 등록·해제가 느림 (Figma 사례) | 다른 VPC/계정에 PrivateLink 로 노출 |
| Cloud Map DNS | 단순 | DNS 캐시로 내려간 IP 로 계속 보냄, 재시도 없음 | 레거시, 비-HTTP |
| **VPC Lattice** | ECS·EKS·EC2·Lambda 를 가로지르는 서비스 네트워크, IAM 인증 정책 | 별도 요금, ALB 의 타깃으로 쓸 수 없음 (아임웹 사례) | 여러 컴퓨팅·계정·VPC 가 섞인 조직 |

> **App Mesh**: AWS App Mesh 는 2026-09-30 에 지원이 종료되었습니다. 아직 쓰고 있다면 Service Connect 나 VPC Lattice 로 옮기세요. 이전 가이드는 [docs/case-studies.md 부록](../../docs/case-studies.md)을 참고하세요.

## 5. 토론 질문
1. 서비스 간 인증(누가 나를 호출했는가)은 어떻게 하나요? → SG 는 네트워크 수준 통제입니다. 애플리케이션 수준 인증은 VPC Lattice 의 IAM 인증 정책(SigV4)이나 mTLS + 앱 검증으로 합니다.
2. backend 태스크가 하나 죽을 때 api 가 받는 영향은 어디서 흡수되나요? → Envoy outlier detection, 재시도, 그리고 backend 앱의 graceful shutdown(Lab 06)입니다.

> **현장 사례**: 아임웹(K6)은 "서비스당 타깃 그룹 5개" 한도 때문에 east-west 를 VPC Lattice 로 재설계했습니다. Figma(G1)는 NLB 타깃 등록 지연을 ECS 를 떠난 이유 중 하나로 들었습니다. [docs/case-studies.md](../../docs/case-studies.md)

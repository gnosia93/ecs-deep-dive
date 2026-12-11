# Lab 09 — GameDay: AWS FIS 로 "정말 버티는가"를 확인한다

**목표**
- 앞에서 만든 장치(그레이스풀 셧다운, Service Connect 재시도, 오토스케일링, 알람)가 실제 장애에서 동작하는지 **실험으로** 확인합니다.
- 실험마다 가설, 중지 조건, 관찰 지표를 정하는 GameDay 진행 방식을 익힙니다.

**소요**: 30분 · **스택**: `EcsDd-GameDay`

---

## 1. 실험 템플릿

| 실험 | 대상 | 가설 | 관찰 |
|---|---|---|---|
| `StopApi30` | api 태스크 30% 종료 | 5xx 비율이 1% 를 넘지 않고, 2분 안에 desired 로 회복한다 | ALB 5xx, running count, 대시보드 오류 수 |
| `StopBackend50` | backend 태스크 50% 종료 | Service Connect 의 outlier detection 과 재시도 덕분에 api 오류가 거의 없다 | `/api/chain` 오류, Service Connect 5xx 지표 |
| `StopApiMass` | api 태스크 90% 종료 | 남은 태스크가 버티는 동안 스케일아웃이 따라잡는다. **이미지 pull 시간이 회복 시간을 좌우한다** | `measure-startup.sh`, p99 지연 |

모든 실험의 **중지 조건**은 `ecsdd-api-5xx-rate` 알람입니다. 알람이 ALARM 이 되면 FIS 가 즉시 실험을 멈춥니다.

## 2. 실습
```bash
source scripts/env.sh
# 배경 부하 (다른 터미널)
k6 run -e BASE_URL=$ALB_URL -e PEAK_RPS=100 labs/06-large-scale-traffic/k6/spike.js
# 실험
labs/09-gameday/run-experiment.sh StopApi30
```
```
template: EXT... (StopApi30)
experiment: EXP...
02:31:10 fis=running    ecsdd-api 2 3 ecsdd-backend 2 2   probe=200
02:31:15 fis=completed  ecsdd-api 2 3 ...                  probe=200
02:31:40 fis=completed  ecsdd-api 3 3 ...                  probe=200
```

![fis](../../docs/images/console-fis-experiment.png)

### 실측 결과 (서울)
| 항목 | 값 |
|---|---|
| 실험 | `StopApi30` (EXP…823LN), 04:49:50 ~ 04:50:19 KST |
| 배경 부하 | `ab -c 10 -t 150 $ALB_URL/api/chain` → 150초간 36,183 요청, 약 241 rps |
| 연결 오류 / 응답 수신 오류 / 비-2xx | **0 / 0 / 0** |
| p99 지연 | 59 ms |
| 회복 | 중지된 태스크를 ECS 가 즉시 대체, 약 1분 안에 desired 복귀 |

> ab 의 `Failed requests` 는 응답 **길이**가 첫 응답과 다르면 실패로 셉니다. 이 앱은 응답에 태스크 ID 가 들어 있어 길이가 계속 달라지므로 `Length` 항목은 무시하고 `Connect/Receive/Exceptions` 와 `Non-2xx` 를 보세요.

### 결과 기록 템플릿
| 항목 | 기록 |
|---|---|
| 실험 / 일시 / 진행자 | |
| 가설 | |
| 실제 결과 (5xx 건수, 회복 시간) | |
| 가설과 다른 점 | |
| 조치 항목 (담당, 기한) | |

이 기록은 ISMS-P 2.12(재해 복구) 와 2.11.5(사고 대응 훈련) 의 훈련 증적으로 쓸 수 있습니다.

## 3. 더 깊이: 네트워크·CPU 장애 주입과 보안의 긴장
FIS 는 Fargate 태스크에 네트워크 지연, 패킷 손실, CPU 부하도 주입할 수 있습니다(`aws:ecs:task-network-latency`, `aws:ecs:task-cpu-stress` 등). 다만 조건이 있습니다.
- 태스크 정의에 `enableFaultInjection: true` (api 태스크 정의는 켜 두었습니다)
- 태스크 안에서 **SSM 에이전트 사이드카**가 실행되어야 하고, 태스크 역할에 SSM 권한이 필요합니다

이 조건은 Lab 03 의 "SSM 채널 차단"과 정면으로 부딪힙니다. 선택지는 다음과 같습니다.
1. 운영에서는 태스크 종료 실험만 하고, 네트워크/CPU 실험은 **스테이징 전용 태스크 정의**에서 한다 (권장)
2. GameDay 기간에만 별도 태스크 정의 리비전을 배포하고, 끝나면 되돌린다 (변경 승인 기록 필수)

보안 통제와 복원력 검증이 부딪히는 지점을 문서로 남기고, 위험평가에서 결정하는 것이 400 레벨의 답입니다.

## 4. 토론 질문
1. `StopApiMass` 에서 회복 시간이 길었다면 어디부터 줄이나요? → `measure-startup.sh` 로 구간을 나눠 보면 대부분 이미지 pull 이나 헬스체크 구간입니다(Lab 01, 06).
2. AZ 하나가 통째로 사라지면? → FIS 의 AZ 단위 시나리오(네트워크 차단)로 실험할 수 있습니다. 서비스의 AZ 리밸런싱(`availabilityZoneRebalancing=ENABLED`)이 장애가 끝난 뒤 태스크를 다시 고르게 분산하는지 확인하세요.

> **현장 사례**: Ramp(G7)는 단일 AZ 의 GPU 용량 부족으로 태스크가 몇 분씩 pending 상태였던 경험 때문에 다중 AZ 와 유연한 인스턴스 요구사항을 씁니다. Smartsheet(G4)는 셀을 한계까지 부하 테스트합니다. [docs/case-studies.md](../../docs/case-studies.md)

# 진행자 가이드

## 준비 (D-3 ~ D-1)
| 항목 | 내용 |
|---|---|
| 계정 | 참가자별 계정(권장) 또는 공유 계정 + 접두사 분리(`-c prefix=ecsdd01`) |
| 할당량 | Fargate On-Demand vCPU, VPC 인터페이스 엔드포인트 수, EIP 는 필요 없음(NAT 없음) |
| 사전 배포 | `EcsDd-Foundation` 은 8~10분 걸리므로 시작 전에 배포해 두면 Lab 00 을 설명 위주로 진행할 수 있습니다 |
| 이미지 | `labs/01/build-push.sh v1 && build-push.sh v2` 를 미리 해 두면 Lab 06/07 이 막히지 않습니다 |
| 반입 | Lab 04 의 풀스루 캐시 첫 pull → 스캔 → 승격은 5~10분 걸립니다. Lab 03 을 진행하는 동안 시작해 두세요 |
| 슬라이드 | `docs/slides/ecs-deep-dive.pptx` — 발표자 노트에 말할 내용과 실측값이 들어 있습니다. 재생성: `python docs/slides/build_deck.py` |

## 시간표 (하루 과정)
| 시간 | 내용 |
|---|---|
| 09:00 | 소개, 아키텍처 (슬라이드 1~4) |
| 09:20 | Lab 00 Foundation (사전 배포 확인) |
| 09:40 | Lab 01 이미지 |
| 10:20 | Lab 02 하드닝 |
| 10:50 | 휴식 |
| 11:00 | Lab 03 로그인 차단 (Lab 04 반입 백그라운드 시작) |
| 11:40 | Lab 04 공급망 |
| 12:20 | 점심 |
| 13:20 | Lab 05 서비스 간 통신 |
| 13:50 | Lab 06 대규모 트래픽 |
| 14:50 | 휴식 |
| 15:00 | Lab 07 배포 |
| 15:45 | Lab 08 관측성, Lab 09 GameDay |
| 16:40 | Lab 10 최신 기능, Lab 11 ISMS-P |
| 17:40 | 정리, Q&A, **삭제** |

반나절 과정이면 00 → 02 → 03 → 06 → 07 → 11 만 진행합니다.

## 자주 막히는 지점
| 증상 | 원인 | 대응 |
|---|---|---|
| 태스크 `CannotPullContainerError` | S3 Gateway 엔드포인트 누락, 또는 이미지 미푸시 | `labs/04/verify-egress.sh`, `aws ecr describe-images` |
| `ResourceInitializationError ... secretsmanager` | 실행 역할 정책 경합(스택 최초 생성) | 현재 코드에서는 수정됨. 예전 코드면 재배포 |
| 풀스루 캐시 pull 이 not found | 생성 템플릿 태그 + customRoleArn 없음 | Lab 04 README 의 함정 참고. CloudTrail `CreateRepository` 확인 |
| BG 배포가 PRE_SCALE_UP 에서 실패 | 이미지 스캔 결과 없음 / Critical | `aws logs tail /aws/lambda/ecsdd-bg-image-gate` 의 verdict |
| BG 업데이트가 `IAM trust relationship` 로 멈춤 | 실패한 BG 전환 후 스택 롤백이 인프라 역할 삭제 | Lab 07 함정 5. 같은 이름의 역할을 임시로 만들어 롤백을 풀고 스택 재생성 |
| `verify-blocked.sh [5]` 가 OPEN | 참가자 역할에 deny 정책이 없음 | 의도된 결과. 정책을 붙여서 BLOCKED 로 바뀌는 것을 보여 주세요 |
| k6 결과에 502 | 앱 keep-alive 가 짧은 다른 앱을 붙인 경우 | Lab 06 5절 |

## 토론 진행 팁
- 각 Lab README 끝의 토론 질문은 정답이 있는 질문이 아니라 **참가자 조직의 현재 상태를 말하게 하는** 질문입니다. 2~3명에게 돌아가며 물어보세요.
- ISMS-P 파트에서는 참가자 중 심사 대응 경험자를 먼저 찾아 경험을 공유하게 하면 좋습니다.
- 사례(docs/case-studies.md)는 날짜를 함께 말하세요. 오래된 글의 한계는 지금은 해결된 경우가 있습니다.

## 끝나고
[docs/cleanup.md](cleanup.md) 를 참가자와 함께 실행하고, `list-stacks` 결과가 비어 있는지 확인한 뒤 종료합니다.

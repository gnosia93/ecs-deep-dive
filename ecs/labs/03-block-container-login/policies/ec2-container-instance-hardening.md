# EC2 launch type / ECS Managed Instances 를 쓸 때 "호스트 경유 로그인" 차단 체크리스트

Fargate 는 고객이 호스트에 접근할 경로 자체가 없습니다. EC2 기반이면 아래를 모두 막아야
"호스트 접속 → docker exec / ctr exec → 컨테이너" 경로가 닫힙니다.

| 경로 | 차단 방법 | 확인 |
|---|---|---|
| SSH | 키 페어 미지정, SG 22 미개방, Bottlerocket(SSH 데몬 없음) | `aws ec2 describe-instances --query 'Reservations[].Instances[].KeyName'` |
| SSM Session Manager → 호스트 | SCP `DenySsmSessionToContainerHosts`, 인스턴스 역할에서 SSM 권한 제거(또는 Bottlerocket admin/control 컨테이너 비활성) | CloudTrail `StartSession` |
| ECS 에이전트 설정 | `/etc/ecs/ecs.config`: `ECS_DISABLE_PRIVILEGED=true`, `ECS_AWSVPC_BLOCK_IMDS=true`, `ECS_ENABLE_TASK_IAM_ROLE=true`, `ECS_ENABLE_TASK_IAM_ROLE_NETWORK_HOST=false` | 런치 템플릿 user-data 리뷰 |
| IMDS 경유 인스턴스 역할 탈취 | IMDSv2 필수 + `HttpPutResponseHopLimit=1` (컨테이너에서 IMDS 도달 불가) | `aws ec2 describe-instances --query '...MetadataOptions'` |
| 컨테이너 탈출 | privileged/host 네임스페이스/호스트 경로 볼륨 금지 (EcsSecurityGuard, Config) | `tools/taskdef-lint.py --all-active` |
| Managed Instances | AWS 가 인스턴스를 관리하며 고객 SSH/SSM 접속을 기본 제공하지 않음. 태스크 정의 하드닝은 동일하게 필요 | - |

import * as cdk from 'aws-cdk-lib';

/**
 * cdk-nag(AwsSolutions) 예외 목록.
 *
 * 원칙: "예외는 사유와 함께 코드에 남긴다". 이 파일의 diff 가 곧 보안 예외 승인 PR 이고,
 * PR 승인 이력이 ISMS-P 2.8.x / 2.9.1 의 변경 승인 증적이 됩니다.
 * 운영 환경으로 옮길 때 [WORKSHOP] 표시가 붙은 항목은 반드시 다시 검토하세요.
 */
const ACKS: Record<string, { id: string; reason: string }[]> = {
  'EcsDd-Foundation': [
    { id: 'AwsSolutions-S1', reason: '[WORKSHOP] 로그 버킷(Flow/ALB) 자체의 서버 액세스 로그는 생략. 운영에서는 중앙 로그 계정 버킷으로 보냄' },
    { id: 'AwsSolutions-EC23', reason: '퍼블릭 ALB 의 80/8080 리스너는 인터넷 수신이 목적. 테스트 리스너는 -c testListenerCidr 로 제한 가능. 엔드포인트 SG 는 VPC CIDR 만 허용' },
  ],
  'EcsDd-SupplyChain': [
    { id: 'AwsSolutions-S1', reason: '[WORKSHOP] 승인 기록 버킷은 버저닝으로 이력 보존. 운영에서는 Object Lock 감사 버킷으로 통합' },
    { id: 'AwsSolutions-CB4', reason: '[WORKSHOP] 빌드 산출물이 없는(승격만 하는) 프로젝트. 운영에서는 CMK 지정' },
    { id: 'AwsSolutions-IAM5', reason: 'ingest/*, approved/* 처럼 리포지토리 "접두사" 단위 권한이 반입 통제의 본질. GetAuthorizationToken 은 리소스 수준 권한 미지원. CodeBuild 기본 로그/리포트 권한' },
  ],
  'EcsDd-Compliance': [
    { id: 'AwsSolutions-S1', reason: '감사 버킷은 CloudTrail 전용(Object Lock + 로그 무결성 검증). 접근 자체는 CloudTrail 데이터 이벤트로 기록하도록 운영에서 확장' },
    { id: 'AwsSolutions-IAM5', reason: 'break-glass 역할은 클러스터 내 "태그된 태스크" 만 허용(aws:ResourceTag 조건). Describe/List 는 리소스 수준 권한 미지원' },
  ],
  'EcsDd-Service': [
    { id: 'AwsSolutions-IAM4', reason: 'Lambda 기본 로그 권한과 ECS blue/green 용 AmazonECSInfrastructureRolePolicyForLoadBalancers 는 AWS 권장 관리형 정책' },
    { id: 'AwsSolutions-IAM5', reason: 'ecr:GetAuthorizationToken / ecs:DescribeServiceRevisions 등은 리소스 수준 권한 미지원. approved/* 는 반입 승인 영역 접두사. 훅 Lambda 버전(:*) 호출 권한' },
    { id: 'AwsSolutions-ECS2', reason: '환경변수에는 비밀이 아닌 설정만 둡니다. 비밀은 secrets(Secrets Manager)로 주입하고 EcsSecurityGuard 가 이름 패턴으로 재검사' },
    { id: 'AwsSolutions-L1', reason: 'python3.14 고정: 리전별 신규 런타임 출시 시차를 피하기 위해 한 단계 아래 GA 런타임 사용. 분기마다 상향 검토' },
    { id: 'AwsSolutions-SMG4', reason: '[WORKSHOP] 데모용 시크릿. 운영에서는 회전 Lambda 연결' },
  ],
  'EcsDd-GameDay': [
    { id: 'AwsSolutions-IAM5', reason: 'FIS 는 실행 시점에 태스크를 해석하므로 리소스를 미리 특정할 수 없음. ecs:cluster 조건으로 범위 제한' },
  ],
  'EcsDd-InsecureDemo': [
    { id: 'AwsSolutions-IAM4', reason: 'Lab 03: 과도 권한의 위험을 보여주기 위한 의도적 설정' },
    { id: 'AwsSolutions-IAM5', reason: 'Lab 03: 의도적 설정' },
    { id: 'AwsSolutions-ECS2', reason: 'Lab 03: 평문 시크릿 환경변수의 위험을 보여주기 위한 의도적 설정' },
    { id: 'AwsSolutions-EC23', reason: 'Lab 03: 의도적 설정' },
  ],
};

export function applyNagSuppressions(stack: cdk.Stack) {
  for (const a of ACKS[stack.stackName] ?? []) cdk.Validations.of(stack).acknowledge(a);
}

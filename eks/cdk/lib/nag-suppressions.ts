import * as cdk from 'aws-cdk-lib';

/**
 * cdk-nag(AwsSolutions) 예외 목록. ECS 워크샵과 같은 원칙: 예외는 사유와 함께 코드에 남긴다.
 * [WORKSHOP] 표시는 운영으로 옮길 때 다시 검토할 항목.
 */
const ACKS: Record<string, { id: string; reason: string }[]> = {
  'EksDd-Foundation': [
    { id: 'AwsSolutions-EC23', reason: '엔드포인트 SG 는 VPC CIDR 에서 443 만 허용. CIDR 이 토큰이라 규칙이 값을 못 읽어 생기는 오탐' },
  ],
  'EksDd-Cluster': [
    { id: 'AwsSolutions-IAM4', reason: 'EKS Auto Mode 클러스터/노드 역할, CloudWatch 에이전트는 AWS 가 기능 추가 때 함께 갱신하는 관리형 정책 사용이 공식 권장' },
    { id: 'AwsSolutions-EKS1', reason: '[WORKSHOP] -c publicAccessCidrs 를 줄 때만 해당. 접속 IP/32 만 허용(0.0.0.0/0 은 config.ts 가 거부). Config 규칙 eksdd-eks-endpoint-no-public-access 가 계속 부적합으로 표시해 잊지 않게 함' },
    { id: 'AwsSolutions-SMG4', reason: '[WORKSHOP] Pod Identity 시연용 시크릿. 운영에서는 회전 Lambda 연결' },
    { id: 'CloudFormation-Validate::W9009', reason: 'EncryptionConfig.Resources 경고: EKS 가 모든 API 데이터를 기본 봉투 암호화하게 바뀐 뒤 생긴 경고. 고객 관리형 키(CMK)를 지정하려면 아직 secrets 를 적어야 함' },
  ],
  'EksDd-Compliance': [],
  'EksDd-GameDay': [
    { id: 'AwsSolutions-IAM4', reason: 'FIS 네트워크 차단 실험용 AWS 관리형 정책(NACL 교체 권한)' },
    { id: 'AwsSolutions-IAM5', reason: 'FIS 로그 전달(logs:CreateLogDelivery 등)은 리소스 수준 권한 미지원' },
  ],
};

export function applyNagSuppressions(stack: cdk.Stack) {
  for (const a of ACKS[stack.stackName] ?? []) cdk.Validations.of(stack).acknowledge(a);
}

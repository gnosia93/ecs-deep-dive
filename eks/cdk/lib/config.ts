import { Node } from 'constructs';

/**
 * EKS 워크샵 설정값. `cdk.json` 의 context 나 `cdk deploy -c key=value` 로 바꿉니다.
 * ECS 워크샵(ecs/cdk/lib/config.ts)과 이름을 최대한 맞췄습니다.
 */
export interface EksWorkshopConfig {
  /** 모든 리소스 이름 접두사 */
  readonly prefix: string;
  /** 클러스터 버전. 지원 종료 전에 올려야 한다(ISMS-P 2.10.8 패치 관리) */
  readonly kubernetesVersion: string;
  /** 0 이면 인터넷 경로가 없는 VPC. 필요한 AWS API 는 전부 VPC 엔드포인트로 */
  readonly natGateways: number;
  /**
   * 쿠버네티스 API 서버의 공개 주소에 접근할 수 있는 IP 대역(쉼표 구분).
   * 빈 값이면 공개 주소를 아예 끈다(VPC 안에서만 kubectl 가능).
   */
  readonly publicAccessCidrs: string[];
  /** 클러스터 관리자 권한을 줄 IAM 역할/사용자 ARN. 빈 값이면 관리자 등록을 건너뜀 */
  readonly adminPrincipalArn: string;
  /** 계정/리전에 GuardDuty detector 가 없을 때만 true */
  readonly enableGuardDuty: boolean;
  /** 컨트롤 플레인(감사) 로그 보관 일수. ISMS-P 2.9.4 는 1년 이상 */
  readonly logRetentionDays: number;
  /** 보안 알림 수신 이메일 (빈 값이면 구독 생략) */
  readonly alertEmail: string;
  /** FIS 가 클러스터 안에 띄우는 파드 이미지(ECR 복사본, @sha256 권장). 빈 값이면 FIS 기본값 */
  readonly fisPodImage: string;
}

function bool(v: unknown, d: boolean): boolean {
  if (v === undefined || v === null) return d;
  if (typeof v === 'boolean') return v;
  return String(v).toLowerCase() === 'true';
}

function num(v: unknown, d: number): number {
  if (v === undefined || v === null || v === '') return d;
  const n = Number(v);
  if (Number.isNaN(n)) throw new Error(`숫자가 아닌 context 값: ${v}`);
  return n;
}

export function loadConfig(node: Node): EksWorkshopConfig {
  const g = (k: string) => node.tryGetContext(k);
  const cidrs = String(g('publicAccessCidrs') ?? '').split(',').map((s) => s.trim()).filter(Boolean);
  for (const c of cidrs) {
    if (c === '0.0.0.0/0') throw new Error('publicAccessCidrs 에 0.0.0.0/0 은 허용하지 않습니다. 접속할 IP/32 를 넣으세요.');
    if (!/^\d+\.\d+\.\d+\.\d+\/\d+$/.test(c)) throw new Error(`CIDR 형식이 아닙니다: ${c}`);
  }
  return {
    prefix: String(g('prefix') ?? 'eksdd'),
    kubernetesVersion: String(g('kubernetesVersion') ?? '1.37'),
    natGateways: num(g('natGateways'), 0),
    publicAccessCidrs: cidrs,
    adminPrincipalArn: String(g('adminPrincipalArn') ?? ''),
    enableGuardDuty: bool(g('enableGuardDuty'), false),
    logRetentionDays: num(g('logRetentionDays'), 365),
    alertEmail: String(g('alertEmail') ?? ''),
    fisPodImage: String(g('fisPodImage') ?? ''),
  };
}

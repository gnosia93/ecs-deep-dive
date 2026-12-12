import { Node } from 'constructs';

/**
 * 워크샵 전체에서 쓰는 설정값.
 * 모든 값은 `cdk.json`의 context 또는 `cdk deploy -c key=value`로 바꿀 수 있습니다.
 * 각 Lab의 README가 "어떤 값을 바꾸고 다시 배포하는지"를 안내합니다.
 */
export type DeploymentStrategyName = 'ROLLING' | 'BLUE_GREEN' | 'CANARY' | 'LINEAR';

export interface WorkshopConfig {
  /** 모든 리소스 이름 접두사 */
  readonly prefix: string;
  /** 0이면 egress-less(인터넷 경로 없는) VPC. Lab 04에서 그 의미를 다룹니다. */
  readonly natGateways: number;
  /** app 리포지토리에 push 된 이미지 태그 (Lab 01) */
  readonly imageTag: string;
  readonly desiredCount: number;
  readonly minCapacity: number;
  readonly maxCapacity: number;
  /** Lab 07 */
  readonly deploymentStrategy: DeploymentStrategyName;
  /** Lab 06: FARGATE + FARGATE_SPOT 혼합 */
  readonly useSpot: boolean;
  /** Lab 08: FireLens(Fluent Bit) 사이드카 */
  readonly useFireLens: boolean;
  /** Lab 05: Service Connect TLS (AWS Private CA 비용 발생) */
  readonly enableServiceConnectTls: boolean;
  /** Lab 10: ECS Managed Instances 용량 공급자 */
  readonly managedInstances: boolean;
  /** Lab 03: 일부러 취약하게 만든 데모 서비스 */
  readonly insecureDemo: boolean;
  /** 계정 단위 설정: ECR Enhanced scanning (Inspector) */
  readonly enableRegistryScanning: boolean;
  /** 계정 단위 설정: ECR managed signing (AWS Signer) */
  readonly enableManagedSigning: boolean;
  /** 계정/리전에 Config recorder 가 없을 때만 true */
  readonly createConfigRecorder: boolean;
  /** 계정/리전에 GuardDuty detector 가 없을 때만 true */
  readonly enableGuardDuty: boolean;
  /** 감사 로그 S3 Object Lock 보존 일수 (워크샵은 1, 운영은 365 이상) */
  readonly auditRetentionDays: number;
  /** 보안 알림 수신 이메일 (빈 값이면 구독 생략) */
  readonly alertEmail: string;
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

export function loadConfig(node: Node): WorkshopConfig {
  const g = (k: string) => node.tryGetContext(k);
  const strategy = String(g('deploymentStrategy') ?? 'BLUE_GREEN').toUpperCase();
  if (!['ROLLING', 'BLUE_GREEN', 'CANARY', 'LINEAR'].includes(strategy)) {
    throw new Error(`deploymentStrategy 는 ROLLING|BLUE_GREEN|CANARY|LINEAR 중 하나여야 합니다: ${strategy}`);
  }
  return {
    prefix: String(g('prefix') ?? 'ecsdd'),
    natGateways: num(g('natGateways'), 0),
    imageTag: String(g('imageTag') ?? 'v1'),
    desiredCount: num(g('desiredCount'), 3),
    minCapacity: num(g('minCapacity'), 3),
    maxCapacity: num(g('maxCapacity'), 60),
    deploymentStrategy: strategy as DeploymentStrategyName,
    useSpot: bool(g('useSpot'), false),
    useFireLens: bool(g('useFireLens'), false),
    enableServiceConnectTls: bool(g('enableServiceConnectTls'), false),
    managedInstances: bool(g('managedInstances'), false),
    insecureDemo: bool(g('insecureDemo'), false),
    enableRegistryScanning: bool(g('enableRegistryScanning'), true),
    enableManagedSigning: bool(g('enableManagedSigning'), false),
    createConfigRecorder: bool(g('createConfigRecorder'), false),
    enableGuardDuty: bool(g('enableGuardDuty'), false),
    auditRetentionDays: num(g('auditRetentionDays'), 1),
    alertEmail: String(g('alertEmail') ?? ''),
  };
}

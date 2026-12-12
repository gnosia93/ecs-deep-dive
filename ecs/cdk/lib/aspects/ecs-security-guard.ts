import * as cdk from 'aws-cdk-lib';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import { IConstruct } from 'constructs';

/**
 * ECS 보안 가드레일 (Policy as Code, 합성 시점).
 *
 * Kubernetes 의 Pod Security Admission / Kyverno 가 "배포 시점"에 막는 것을
 * ECS 에서는 IaC 합성 시점(이 Aspect) + CI 린트(tools/taskdef-lint.py) + 탐지(AWS Config) 의 3중으로 막습니다.
 * ECS API 에는 RegisterTaskDefinition 의 privileged/readonly 등을 IAM 조건키로 막는 수단이 없기 때문입니다.
 *
 *   mode=error : 위반 시 `cdk synth` 자체가 실패 (기본값)
 *   mode=warn  : 경고만 (Lab 03 취약 데모 스택 전용)
 */
export type GuardRule =
  | 'READONLY_ROOT'
  | 'NON_ROOT_USER'
  | 'NO_PRIVILEGED'
  | 'DROP_ALL_CAPS'
  | 'NO_PLAINTEXT_SECRET_ENV'
  | 'LOGGING_REQUIRED'
  | 'NO_LATEST_TAG'
  | 'NO_HOST_NAMESPACES'
  | 'AWSVPC_ONLY'
  | 'NO_EXEC'
  | 'NO_PUBLIC_IP';

const EXEMPT_KEY = 'ecsdd:guard-exempt';
const SECRET_NAME = /(PASSWORD|PASSWD|SECRET|TOKEN|PRIVATE_KEY|ACCESS_KEY|API_KEY|CREDENTIAL)/i;

interface Exemption { container: string; rules: GuardRule[]; reason: string }

export class EcsSecurityGuard implements cdk.IAspect {
  /**
   * 예외는 반드시 사유와 함께 코드에 남깁니다 → 코드 리뷰(PR 승인) 자체가 예외 승인 증적 (ISMS-P 2.9.1)
   */
  public static exempt(taskDefinition: ecs.TaskDefinition, container: string, rules: GuardRule[], reason: string) {
    if (!reason || reason.length < 10) throw new Error('예외 사유를 구체적으로 적어야 합니다.');
    taskDefinition.node.addMetadata(EXEMPT_KEY, { container, rules, reason } satisfies Exemption);
  }

  constructor(private readonly mode: 'error' | 'warn' = 'error') {}

  public visit(node: IConstruct): void {
    if (node instanceof ecs.CfnTaskDefinition) this.checkTaskDefinition(node);
    if (node instanceof ecs.CfnService) this.checkService(node);
  }

  private report(node: IConstruct, rule: GuardRule, msg: string) {
    const text = `[EcsSecurityGuard:${rule}] ${msg}`;
    if (this.mode === 'error') cdk.Annotations.of(node).addError(text);
    else cdk.Annotations.of(node).addWarningV2(`ecsdd-guard-${rule}`, text);
  }

  private exemptions(node: ecs.CfnTaskDefinition): Exemption[] {
    const parent = node.node.scope;
    if (!parent) return [];
    return parent.node.metadata.filter(m => m.type === EXEMPT_KEY).map(m => m.data as Exemption);
  }

  private checkTaskDefinition(td: ecs.CfnTaskDefinition) {
    const stack = cdk.Stack.of(td);
    const resolved = stack.resolve(td.containerDefinitions) as any[] | undefined;
    const exemptions = this.exemptions(td);
    const isExempt = (c: string, r: GuardRule) => exemptions.some(e => e.container === c && e.rules.includes(r));

    if (td.networkMode !== 'awsvpc') this.report(td, 'AWSVPC_ONLY', `networkMode=${td.networkMode}: 태스크별 ENI/SG 격리를 위해 awsvpc 만 허용`);
    if (td.pidMode === 'host' || td.ipcMode === 'host') this.report(td, 'NO_HOST_NAMESPACES', 'pidMode/ipcMode=host 는 호스트 프로세스 노출');

    for (const c of resolved ?? []) {
      const name: string = c.name;
      const chk = (rule: GuardRule, ok: boolean, msg: string) => {
        if (!ok && !isExempt(name, rule)) this.report(td, rule, `container "${name}": ${msg}`);
      };
      chk('READONLY_ROOT', c.readonlyRootFilesystem === true, 'readonlyRootFilesystem=true 필요 (쓰기는 /tmp 볼륨으로)');
      const user = c.user === undefined ? undefined : String(c.user);
      chk('NON_ROOT_USER', !!user && !/^(0|root)(:|$)/.test(user), `user=${user ?? '(미지정=root)'} - UID != 0 지정 필요`);
      chk('NO_PRIVILEGED', c.privileged !== true, 'privileged=true 금지');
      const drops: string[] = c.linuxParameters?.capabilities?.drop ?? [];
      chk('DROP_ALL_CAPS', drops.includes('ALL'), 'linuxParameters.capabilities.drop 에 ALL 필요');
      const leaked = (c.environment ?? []).filter((e: any) => SECRET_NAME.test(e.name)).map((e: any) => e.name);
      chk('NO_PLAINTEXT_SECRET_ENV', leaked.length === 0, `평문 환경변수에 시크릿으로 보이는 키: ${leaked.join(', ')} → secrets(Secrets Manager/SSM) 사용`);
      chk('LOGGING_REQUIRED', !!c.logConfiguration, 'logConfiguration 필수 (태스크가 사라지면 로그도 사라짐)');
      const image = typeof c.image === 'string' ? c.image : undefined;
      chk('NO_LATEST_TAG', !image || !(/:latest$/.test(image) || !/[:@]/.test(image.split('/').pop() ?? '')), `image=${image} - latest/무태그 금지`);
    }
  }

  private checkService(svc: ecs.CfnService) {
    if (svc.enableExecuteCommand === true) {
      this.report(svc, 'NO_EXEC', 'enableExecuteCommand=true - 운영 서비스는 ECS Exec 금지 (break-glass 절차로만, Lab 03)');
    }
    const stack = cdk.Stack.of(svc);
    const net = stack.resolve(svc.networkConfiguration) as any;
    if (net?.awsvpcConfiguration?.assignPublicIp === 'ENABLED') {
      this.report(svc, 'NO_PUBLIC_IP', 'assignPublicIp=ENABLED 금지');
    }
  }
}

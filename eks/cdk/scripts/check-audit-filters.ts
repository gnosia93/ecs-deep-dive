/**
 * kind 의 실제 감사 로그(JSON Lines)를 ComplianceStack 의 지표 필터 패턴에 넣어 본다.
 * aws logs test-metric-filter 는 패턴만 시험하는 API 라서 AWS 에 아무것도 만들지 않는다.
 */
import { readFileSync } from 'fs';
import { execFileSync } from 'child_process';
import { AUDIT_DETECTIONS } from '../lib/compliance-stack';

const lines = readFileSync(process.env.AUDIT_LOG!, 'utf8').split('\n').filter(Boolean);
const events = lines.map((l) => JSON.parse(l));
// 각 탐지가 "잡아야 할" 이벤트와 "잡으면 안 되는" 이벤트를 고른다
const sub = (e: any) => e.objectRef?.subresource;
const want: Record<string, (e: any) => boolean> = {
  PodExec: (e) => sub(e) === 'exec',
  PodAttachOrPortForward: (e) => sub(e) === 'attach' || sub(e) === 'portforward',
  EphemeralContainer: (e) => sub(e) === 'ephemeralcontainers',
  NodesProxy: (e) => e.objectRef?.resource === 'nodes' && sub(e) === 'proxy',
  RbacChange: (e) => ['roles', 'rolebindings', 'clusterroles', 'clusterrolebindings'].includes(e.objectRef?.resource)
    && ['create', 'update', 'patch', 'delete'].includes(e.verb) && !/^(system|eks):/.test(e.user?.username),
  GuardrailChange: (e) => /validatingadmissionpolic|networkpolicies/.test(e.objectRef?.resource ?? '')
    && ['create', 'update', 'patch', 'delete'].includes(e.verb) && !/^(system|eks):/.test(e.user?.username),
  SecretReadByHuman: (e) => e.objectRef?.resource === 'secrets' && ['get', 'list', 'watch'].includes(e.verb)
    && !/^(system|eks):/.test(e.user?.username),
  AnonymousRequest: (e) => (e.user?.username === 'system:anonymous' && !!e.objectRef?.resource) || e.responseStatus?.code === 401,
};
let bad = 0;
const pick = <T>(xs: T[], n: number) => xs.filter((_, i) => i % Math.max(1, Math.floor(xs.length / n)) === 0).slice(0, n);
for (const d of AUDIT_DETECTIONS) {
  // 인증 실패(401)는 ResponseStarted 로만 남으므로 그것도 포함
  const done = events.filter((e) => e.stage === 'ResponseComplete' || e.responseStatus?.code === 401);
  const pos = pick(done.filter(want[d.name]), 20);
  const neg = pick(done.filter((e) => !want[d.name](e)), 30);
  if (pos.length === 0) { console.log(`SKIP ${d.name.padEnd(24)} (로그에 해당 이벤트 없음)`); continue; }
  const msgs = [...pos, ...neg].map((e) => JSON.stringify(e));
  const out = JSON.parse(execFileSync('aws', ['logs', 'test-metric-filter', '--filter-pattern', d.pattern,
    '--log-event-messages', ...msgs, '--output', 'json', '--region', process.env.AWS_REGION ?? 'ap-northeast-2']).toString());
  const hit = new Set<number>((out.matches ?? []).map((m: any) => m.eventNumber - 1));
  const missed = pos.filter((_, i) => !hit.has(i)).length;
  const falsePos = neg.filter((_, i) => hit.has(pos.length + i)).length;
  const ok = missed === 0 && falsePos === 0;
  if (!ok) bad++;
  const codes = [...new Set(pos.map((e) => e.responseStatus?.code))].join('/');
  console.log(`${ok ? 'PASS' : 'FAIL'} ${d.name.padEnd(24)} 잡음 ${pos.length - missed}/${pos.length} (응답코드 ${codes}), 오탐 ${falsePos}/${neg.length}`);
}
process.exit(bad ? 1 : 0);

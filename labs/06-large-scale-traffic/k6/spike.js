// Lab 06 - 스파이크 부하 시나리오 (k6)
//   k6 run -e BASE_URL=$ALB_URL labs/06-large-scale-traffic/k6/spike.js
//
// 관찰 포인트
//   - 0→ 목표 RPS 로 급증할 때 첫 스케일아웃까지 걸리는 시간 (알람 평가 ~1-3분 + 태스크 기동)
//   - 그 사이 p99 지연과 오류율 → "스케일아웃은 늦다"를 체감하고 base 용량/예측 스케일링의 필요성 이해
//   - 램프다운 후 스케일인 쿨다운(300s) 동안 태스크 수가 유지되는지
import http from 'k6/http';
import { check } from 'k6';
import { Rate, Trend } from 'k6/metrics';

const BASE = __ENV.BASE_URL;
const PEAK = Number(__ENV.PEAK_RPS || 400);
const errors = new Rate('app_errors');
const color = new Trend('blue_share');

export const options = {
  discardResponseBodies: false,
  scenarios: {
    spike: {
      executor: 'ramping-arrival-rate', // 응답이 느려져도 도착률을 유지 = 실제 사용자 트래픽에 가까움
      startRate: 20, timeUnit: '1s',
      preAllocatedVUs: 200, maxVUs: 2000,
      stages: [
        { target: 20, duration: '1m' },      // 워밍업
        { target: PEAK, duration: '30s' },   // 급증
        { target: PEAK, duration: '8m' },    // 유지: 스케일아웃 관찰
        { target: 20, duration: '1m' },      // 감소
        { target: 20, duration: '6m' },      // 스케일인 관찰
      ],
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(99)<1500'],
  },
};

export default function () {
  // CPU 를 쓰는 요청 70% + 서비스 간 호출 30%
  const r = Math.random() < 0.7
    ? http.get(`${BASE}/api/work?ms=${__ENV.WORK_MS || 30}`, { tags: { name: 'work' } })
    : http.get(`${BASE}/api/chain`, { tags: { name: 'chain' } });
  const ok = check(r, { 'status 200': (x) => x.status === 200 });
  errors.add(!ok);
  if (ok) color.add(r.headers['X-App-Color'] === 'blue' ? 1 : 0);
}

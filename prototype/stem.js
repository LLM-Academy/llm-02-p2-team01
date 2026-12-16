// 냄새 줄기 계산: 센서가 냄새를 잡으면 어느 배출원에서 와서 바람 따라 얼마나 묽어지는지 정한다. 그리는 일은 index.html fitModel 이 한다.
// 서버 예보(backend/forecast.py carry)와 같은 계산이다. 한쪽을 고치면 다른 쪽도 고친다(tests/test_map_stem.py 가 견준다).

// 바람이 이보다 약하면 고요(보퍼트 풍력 0, 0.3m/s 미만)라 냄새가 흘러가지 않는다. backend/forecast.py CALM 과 같다
export const CARRY_CALM = 0.3, CARRY_X0 = 250, OU_EDGES = [1, 10, 15, 20], SENSOR_HIT = 3;
// 단계 → OU 는 그 단계의 아래 경계(가장 옅게). 경계는 backend/odor_units.py 와 같다(1 OU 최소감지 · 10·15·20 OU 악취방지법 배출허용기준)
export const ouLow = level => OU_EDGES[Math.min(level, 5) - 2], lvOfOU = ou => OU_EDGES.filter(e => ou >= e).length + 1;
// 바람이 좌우로 흔들리는 크기와 지속 시간 [풍속 칸, σv(m/s), 초]. AWS 846 1분 자료로 잰 값(backend/forecast.py MEANDER 와 같다)
export const MEANDER = {day: [[0.5, 0.31, 165], [1.0, 0.7, 159], [2.5, 1.25, 104], [5.0, 1.3, 90]], night: [[0.5, 0.23, 140], [1.0, 0.46, 161], [2.5, 0.95, 162], [5.0, 0.98, 59]]};
// 줄기의 옆 너비 σy: Briggs 시골 식(낮 D·밤 F)에 바람의 흔들림(Taylor 식)을 더한다. 서버 _sy 와 같다
const carrySy = (x, ws, n) => {
  const [, sv, tl] = MEANDER[n ? "night" : "day"].reduce((a, b) => Math.abs(b[0] - ws) < Math.abs(a[0] - ws) ? b : a), t = x / ws;
  return Math.hypot((n ? 0.04 : 0.08) * x / Math.sqrt(1 + 1e-4 * x), sv * Math.sqrt(2 * tl * (t - tl * (1 - Math.exp(-t / tl)))));
};
const carrySigma = (x, ws, n) => carrySy(x, ws, n) * (n ? 0.016 * x / (1 + 3e-4 * x) : 0.06 * x / Math.sqrt(1 + 0.0015 * x));
// src 에서 (dx, dy) 까지 바람(wd 쪽에서 불어옴) 따라 묽어지는 정도 ln(묽어진 배수). 가우스 연기 모형(Briggs 시골 식, 낮 D·밤 F). 바람 아래쪽이 아니거나 너무 묽으면 Infinity
export function carryDecay(src, dx, dy, wd, ws, night) {
  const to = (wd + 180) * Math.PI / 180, ex = dx - src[0], ey = dy - src[1];
  let x = ex * Math.sin(to) + ey * Math.cos(to); const y = -ex * Math.cos(to) + ey * Math.sin(to);
  if (x <= 0) return Infinity;
  x = Math.max(x, CARRY_X0);
  const sy = carrySy(x, ws, night), ratio = carrySigma(CARRY_X0, ws, night) / carrySigma(x, ws, night) * Math.exp(-y * y / (2 * sy * sy));
  return ratio < 1e-9 ? Infinity : Math.log(1 / ratio);
}
export const carryVal = (ou0, src, dx, dy, wd, ws, night) => { const d = carryDecay(src, dx, dy, wd, ws, night); return d === Infinity ? 0 : ou0 * Math.exp(-d); };

// D: 지도 자료(data.js), cellOf(x, y): 그 자리의 칸 번호, VENTS: 실제 배출원 자리 [[x, y], …]
export function createStem({ D, cellOf, VENTS }) {
  // a 에서 b 까지 곧게 갈 때 밤공기가 못 넘는 산(D.meta.climb 보다 높은 땅)이 없는가. 낮과 센 바람은 산을 넘는다
  function hillOpen(a, b, speed, night) {
    const top = night && D.meta.climb ? D.meta.climb[speed.toFixed(1)] : undefined;
    if (top === undefined) return true;
    const n = Math.floor(Math.hypot(b[0] - a[0], b[1] - a[1]) / D.meta.res) + 2;
    for (let i = 0; i < n; i++) if (D.terrain[cellOf(a[0] + (b[0] - a[0]) * i / (n - 1), a[1] + (b[1] - a[1]) * i / (n - 1))] > top) return false;
    return true;
  }
  // 센서에 잡힌 냄새가 어느 배출원에서 왔나: 바람 위쪽(풍향에서 30° 안, 없으면 60° 안)의 실제 배출원 가운데 센서까지 가장 덜 묽어지는 곳.
  // 거리는 묻지 않는다(먼 센서에 잡혔으면 먼 배출원에서 이어진 것이다). 줄기 축은 배출원 → 센서 방향(axis)이라 센서를 지난다
  function upwindVent(p, wd, ws, night) {
    for (const lim of [30, 60]) {
      let best = null;
      VENTS.forEach(v => {
        if (Math.hypot(v[0] - p[0], v[1] - p[1]) < 1) return;
        const axis = (Math.atan2(v[0] - p[0], v[1] - p[1]) * 180 / Math.PI + 360) % 360, off = Math.abs(((axis - wd) % 360 + 540) % 360 - 180);
        if (off > lim) return;
        const d = carryDecay(v, p[0], p[1], axis, ws, night);
        if (d < Infinity && (!best || d < best.dec)) best = { v, dec: d, axis };
      });
      if (best) return best;
    }
    return null;
  }
  // 줄기가 시작되는 배출원: 예측 모델에서 그 동 냄새에 보탠 몫이 가장 큰 곳(data/stems.js, 구청 화면 의심 후보와 같은 순서).
  // 센서보다 바람 아래쪽(풍향에서 90° 넘게 벗어난 곳)이면 바람을 거슬러 그리게 되니 다음 순위로 넘어간다. 알맞은 곳이 없으면 upwindVent
  function stemFrom(key, zid, p, wd, ws, night) {
    const S = window.SUMGIL_STEMS;
    for (const n of (S && (S.rank[key.replace(/_e[\d.]+$/, "")] || {})[zid]) || []) {
      const v = S.points[n], axis = (Math.atan2(v[0] - p[0], v[1] - p[1]) * 180 / Math.PI + 360) % 360;
      if (Math.abs(((axis - wd) % 360 + 540) % 360 - 180) > 90) continue;
      return { v, dec: carryDecay(v, p[0], p[1], axis, ws, night), axis };
    }
    return upwindVent(p, wd, ws, night);
  }
  return { hillOpen, stemFrom };
}

// 강·하천·호수 물결(3D 지도 index.html). 바닥 그림의 물색 위에 잔물결을 얹고, 강과 하천은 물길을 따라 흐르게 한다.
// 흐르는 방향은 자료가 없어 지리로 정한 가정이다: 금호강(가장 넓은 물)은 서쪽(낙동강 쪽)으로, 금호강과 만나는 하천은 만나는 쪽으로.
// 빠르기도 지도에서 보이도록 정한 가정값이다(실제 유속이 아니다). 보여 주기만 하고 냄새 계산에는 쓰지 않는다.

export const FLOW = { speed: 5, cycle: 6, texSize: 2048 };  // speed m/초(가정), cycle 물결을 새로 잇는 주기(초), texSize 방향 그림 가로(px, 세로는 범위 비율대로)

const norm = (x, y) => { const n = Math.hypot(x, y) || 1; return [x / n, y / n]; };
const pairs = r => (typeof r[0] === "number" ? Array.from({ length: r.length / 2 }, (_, i) => [r[2 * i], r[2 * i + 1]]) : r);  // [x,y,x,y…] 도 받는다
function segDist(px, py, [ax, ay], [bx, by]) {
  const dx = bx - ax, dy = by - ay, t = Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy || 1)));
  return Math.hypot(px - ax - t * dx, py - ay - t * dy);
}

// 큰 강 줄기(차례로 이어진 토막들 [[a, b], …])의 토막마다 흐르는 방향. 줄기의 두 끝 가운데 서쪽 끝이 하류다.
export function riverDirs(river) {
  const segs = (river || []).filter(l => l.length >= 2).map(l => [l[0], l[l.length - 1]]);
  if (!segs.length) return [];
  const first = segs[0][0], last = segs[segs.length - 1][1], toFirst = first[0] <= last[0];
  return segs.map(([a, b]) => ({ a, b, dir: toFirst ? norm(a[0] - b[0], a[1] - b[1]) : norm(b[0] - a[0], b[1] - a[1]) }));
}

// 다각형 둘레를 토막들 [{a, b}, …]로
export const ringSegs = poly => { const p = pairs(poly); return p.map((a, i) => ({ a, b: p[(i + 1) % p.length] })); };

// 하천 면(둘레 점들)의 흐르는 방향. axis: 하천 전체의 긴 방향(큰 강(main: 토막들)과 가까운 끝 쪽을 향한다).
// edges: 둘레의 긴 변마다 그 자리의 방향(굽은 하천도 물가를 따라 흐르게).
// 큰 강과 만나지 않는 하천(가장 가까운 곳이 FAR_M 보다 멀다)은 방향을 정할 근거가 없어 흐르게 하지 않는다(axis [0, 0]).
export const FAR_M = 1500;
export function streamDirs(poly, main = []) {
  const pts = pairs(poly), n = pts.length;
  const cx = pts.reduce((s, p) => s + p[0], 0) / n, cy = pts.reduce((s, p) => s + p[1], 0) / n;
  let sxx = 0, sxy = 0, syy = 0;
  pts.forEach(([x, y]) => { sxx += (x - cx) ** 2; sxy += (x - cx) * (y - cy); syy += (y - cy) ** 2; });
  const th = 0.5 * Math.atan2(2 * sxy, sxx - syy);
  let axis = [Math.cos(th), Math.sin(th)];
  if (main.length) {  // 긴 방향의 두 끝 가운데 큰 강에 가까운 끝이 하류
    if (Math.min(...pts.map(p => Math.min(...main.map(s => segDist(p[0], p[1], s.a, s.b))))) > FAR_M) return { axis: [0, 0], edges: [] };
    const proj = pts.map(p => (p[0] - cx) * axis[0] + (p[1] - cy) * axis[1]);
    const far = (p) => Math.min(...main.map(s => segDist(p[0], p[1], s.a, s.b)));
    const hi = pts[proj.indexOf(Math.max(...proj))], lo = pts[proj.indexOf(Math.min(...proj))];
    if (far(lo) < far(hi)) axis = [-axis[0], -axis[1]];
  }
  const edges = [];
  for (let i = 0; i < n; i++) {
    const a = pts[i], b = pts[(i + 1) % n], len = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (len < 12) continue;
    let d = norm(b[0] - a[0], b[1] - a[1]);
    const along = d[0] * axis[0] + d[1] * axis[1];
    if (Math.abs(along) < 0.35) continue;  // 하천 끝을 막는 짧은 변은 뺀다
    if (along < 0) d = [-d[0], -d[1]];
    edges.push({ a, b, dir: d });
  }
  return { axis, edges };
}

// 상자 흐림(반지름 rad). 그림은 가로 NW, 세로 NH 칸이고 줄 우선으로 펴 있다. 가로로 한 번, 세로로 한 번 흐린다
function blur(src, NW, NH, rad) {
  const tmp = new Float32Array(src.length), w = 2 * rad + 1;
  for (let pass = 0; pass < 2; pass++) {
    const from = pass ? tmp : src, to = pass ? src : tmp, step = pass ? NW : 1, lines = pass ? NW : NH, len = pass ? NH : NW;
    for (let r = 0; r < lines; r++) {
      const base = pass ? r : r * NW;
      let sum = 0;
      for (let i = -rad; i <= rad; i++) sum += from[base + Math.max(0, Math.min(len - 1, i)) * step];
      for (let i = 0; i < len; i++) {
        to[base + i * step] = sum / w;
        sum += from[base + Math.min(len - 1, i + rad + 1) * step] - from[base + Math.max(0, i - rad) * step];
      }
    }
  }
}

// 그림 크기: 가로 size px, 세로는 범위(box = [서, 남, 동, 북] m) 비율대로
export const texDims = (box, size) => [size, Math.max(1, Math.round(size * (box[3] - box[1]) / (box[2] - box[0])))];

// 방향 그림(RGBA): R·G = 흐르는 방향(동·북, 0~255 가운데 128 이 0), A = 물인 곳. 줄 0 이 남쪽 끝이다.
function flowData({ water, river, lakes, box, size }) {
  const [NW, NH] = texDims(box, size), k = NW / (box[2] - box[0]), cv = document.createElement("canvas"); cv.width = NW; cv.height = NH;
  const gx = cv.getContext("2d", { willReadFrequently: true });
  const X = x => (x - box[0]) * k, Y = y => (box[3] - y) * k;
  const col = ([dx, dy]) => `rgb(${Math.round(128 + dx * 127)},${Math.round(128 + dy * 127)},0)`;
  const ring = r => { gx.beginPath(); pairs(r).forEach(([x, y], i) => (i ? gx.lineTo(X(x), Y(y)) : gx.moveTo(X(x), Y(y)))); gx.closePath(); };
  const line = (a, b, d, w) => { gx.strokeStyle = col(d); gx.lineWidth = w * k; gx.beginPath(); gx.moveTo(X(a[0]), Y(a[1])); gx.lineTo(X(b[0]), Y(b[1])); gx.stroke(); };
  gx.lineCap = "round";
  const main = riverDirs(river), big = [...water].sort((a, b) => b.area - a.area)[0];
  water.forEach(w => {
    gx.save(); ring(w.poly); gx.clip();
    if (w === big && main.length) {
      const avg = norm(main.reduce((s, m) => s + m.dir[0], 0), main.reduce((s, m) => s + m.dir[1], 0));
      gx.fillStyle = col(avg); gx.fillRect(0, 0, NW, NH);
      [...main].reverse().forEach(m => line(m.a, m.b, m.dir, 1100));
    } else {
      const s = streamDirs(w.poly, big ? ringSegs(big.poly) : []);  // 큰 강 면의 둘레와 가까운 끝이 하류
      gx.fillStyle = col(s.axis); gx.fillRect(0, 0, NW, NH);
      s.edges.forEach(e => line(e.a, e.b, e.dir, 70));
    }
    gx.restore();
  });
  gx.fillStyle = "rgb(128,128,0)";  // 못·저수지: 흐르지 않고 제자리에서 일렁인다
  (lakes || []).forEach(r => { ring(r); gx.fill(); });
  const NC = NW * NH, px = gx.getImageData(0, 0, NW, NH).data, a = new Float32Array(NC), u = new Float32Array(NC), v = new Float32Array(NC);
  for (let i = 0; i < NC; i++) { const al = px[4 * i + 3] / 255; a[i] = al; u[i] = (px[4 * i] - 128) / 127 * al; v[i] = (px[4 * i + 1] - 128) / 127 * al; }
  const a2 = a.slice();
  blur(u, NW, NH, 5); blur(v, NW, NH, 5); blur(a, NW, NH, 5); blur(a2, NW, NH, 1);
  const out = new Uint8Array(NC * 4);
  for (let r = 0; r < NH; r++) for (let c = 0; c < NW; c++) {
    const i = r * NW + c, o = ((NH - 1 - r) * NW + c) * 4, w = a[i] > 1e-4 ? 1 / a[i] : 0;
    out[o] = 128 + Math.max(-1, Math.min(1, u[i] * w)) * 127; out[o + 1] = 128 + Math.max(-1, Math.min(1, v[i] * w)) * 127;
    out[o + 3] = Math.min(1, a2[i]) * 255;
  }
  return out;
}

const VERT = `
attribute vec4 color;
varying vec2 vUv; varying float vFade;
#include <fog_pars_vertex>
void main() {
  vUv = uv; vFade = color.a;
  vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
  gl_Position = projectionMatrix * mvPosition;
  #include <fog_vertex>
}`;
const FRAG = `
uniform sampler2D uFlow; uniform float uTime; uniform float uLight; uniform vec2 uSize; uniform float uSpeed; uniform float uCycle; uniform vec2 uOff;
varying vec2 vUv; varying float vFade;
#include <fog_pars_fragment>
float hash(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y);
}
float ripple(vec2 p) { return 0.5 * noise(p / 13.0) + 0.32 * noise(p / 5.5 + 7.3) + 0.18 * noise(p / 2.6 + 3.1); }  // 잔물결: 13m·5.5m·2.6m 결을 섞는다
void main() {
  vec4 f = texture2D(uFlow, vUv);
  float m = smoothstep(0.3, 0.75, f.a) * vFade;
  if (m < 0.01) discard;
  vec2 d = f.rg * 2.0 - 1.0;
  vec2 p = vUv * uSize + uOff;  // 물결 무늬 자리(지도 좌표 m)
  p += vec2(sin(uTime * 0.5 + p.y / 45.0), cos(uTime * 0.4 + p.x / 45.0)) * 1.5;  // 제자리 일렁임(호수도 움직인다)
  float ph = uTime / uCycle, a = fract(ph), b = fract(ph + 0.5);
  vec2 off = d * uSpeed * uCycle;
  float n = mix(ripple(p - off * b + 53.0), ripple(p - off * a), 1.0 - abs(2.0 * a - 1.0));  // 두 겹을 번갈아 이어 끊기지 않게
  float glint = smoothstep(0.58, 0.74, n), trough = smoothstep(0.44, 0.3, n);
  vec3 col = mix(vec3(0.16, 0.40, 0.62), vec3(1.0), glint);
  gl_FragColor = vec4(col * mix(0.55, 1.0, uLight), m * (glint * 0.34 * mix(0.45, 1.0, uLight) + trough * 0.13));
  #include <colorspace_fragment>
  #include <fog_fragment>
}`;

// 지형과 같은 모양(geometry)에 물결만 그리는 겹을 만든다. 물 자료가 없으면 null.
// box: 지형 네모의 [서, 남, 동, 북] 끝(지도 좌표 m). geometry 의 uv 가 이 네모 전체를 0~1 로 덮는다.
export function createWater(THREE, { geometry, box, water, river, lakes = [] }) {
  if (!water || !water.length) return null;
  const N = FLOW.texSize, [NW, NH] = texDims(box, N);
  const tex = new THREE.DataTexture(flowData({ water, river, lakes, box, size: N }), NW, NH, THREE.RGBAFormat);
  tex.magFilter = tex.minFilter = THREE.LinearFilter; tex.needsUpdate = true;
  const mat = new THREE.ShaderMaterial({
    uniforms: THREE.UniformsUtils.merge([THREE.UniformsLib.fog, { uFlow: { value: null }, uTime: { value: 0 }, uLight: { value: 1 }, uSize: { value: new THREE.Vector2(box[2] - box[0], box[3] - box[1]) },
      uSpeed: { value: FLOW.speed }, uCycle: { value: FLOW.cycle }, uOff: { value: new THREE.Vector2(box[0], box[1]) } }]),
    vertexShader: VERT, fragmentShader: FRAG, fog: true, transparent: true, depthWrite: false,
    polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -4,
  });
  mat.uniforms.uFlow.value = tex;
  const mesh = new THREE.Mesh(geometry, mat);
  mesh.renderOrder = 1.5;  // 바닥 그림(가까이 볼 때 조각 포함) 위, 냄새 색 아래
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;  // 움직임 줄이기 설정이면 물결을 멈춰 둔다
  return {
    mesh,
    tick(dt, light = 1) { if (!still) mat.uniforms.uTime.value += dt; mat.uniforms.uLight.value = Math.max(0.2, Math.min(1, light)); },
    setLakes(ls) { tex.image.data.set(flowData({ water, river, lakes: ls, box, size: N })); tex.needsUpdate = true; },
  };
}

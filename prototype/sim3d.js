// 구청 「배출 변경 시뮬레이션」(screens/public-sim.html)의 3D 보기. 그 화면을 열 때 import("/sim3d.js")로 불러와 바꾸기 전·바꾼 뒤 지도를 하나씩 만든다.
// - 첫 화면 3D 지도(index.html)와 따로 만든 가벼운 3D다(2026-12-13 이찬영 결정: index.html 은 고치지 않는다).
//   땅 높이(data.js terrain), 건물 상자(data.js buildings), 물·강·동 경계를 그린 바닥, 냄새 단계 색만 그린다.
//   길·다리·건물 바닥 모양·안개 입자·그림자는 없다.
// - 확산을 새로 계산하지 않는다. 시뮬레이션 화면이 계산한 칸 단계(평면 지도와 같은 값)를 받아 칠하기만 한다.
// - 서버로 보내거나 기기에 저장하는 것이 없다. 배출원은 화면이 준 글자(종류·동 이름)만 쓴다.
// - Three.js 는 첫 화면과 같은 0.160.0 이다(public-sim.html 의 importmap).
// - 바람이 거의 없는 시각(0.3m/s 미만)은 화면이 고인 색 그림과 피어오를 자리를 준다. 그 자리에서 첫 화면과 같은 모양의 연기 입자가
//   피어오르고, 그 시각을 보는 동안만 움직인다(움직임 줄이기 설정이면 멈춘 모양).
// - 두 지도를 나란히 둘 때 한쪽을 끌거나 확대하면 다른 쪽도 같이 움직이도록 보는 자리를 주고받는다(onView · setView, 2026-12-15 이찬영 확인).
// - inset 을 주면 지도 왼쪽 아래에 그 네모(염색산단 둘레)를 바로 위에서 크게 본 작은 그림을 둔다. 같은 장면을 한 번 더 그려 옮겨 둔다.
//   배출원을 옮기거나 새로 놓을 자리는 바꾼 뒤 지도의 이 작은 그림을 눌러 고른다(setPicking · onPick, 2026-12-15 이찬영 요청).
// - 처음 보기는 동 이름표가 모두 보이게 동네 가운데를 잡고, 북쪽이 위로 오게 살짝(TILT) 기울여 본다. 계산 범위 밖은 둘레 대구 지도 그림
//   (data/context.webp, 첫 화면 3D 지도와 같은 그림)을 낮은 땅 높이에 깔아 칸을 채운다. 보여 주기만 하고 계산에는 쓰지 않는다(2026-12-15 이찬영 요청).
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

// ---- 3D 도우미 (tests/test_officer_sim_3d.py 가 같이 쓴다) ----
// 보이는 모양은 첫 화면 3D 지도와 맞춘다: 땅 높이 1.3배, 건물 높이 1.4배 + 1m, 단계별 투명도, 5칸(200m) 흐림에 원래 칸 30% 남김.
// 흐리는 것은 보이는 색뿐이다. 칸 단계 숫자와 동 단계는 화면이 준 값 그대로다.
const EXAG = 1.3, BLD_K = 1.4, FADE_MS = 900;
// 계산 범위 가장자리 EDGE_RAMP(m) 띠의 땅을 낮은 땅 높이(base)로 서서히 내린다(d = 가장자리까지 거리 m). 둘레에 평평하게 깐 대구 지도와 이어지게 한다.
// 첫 화면 3D 지도가 둘레 높이 자료 없이 열릴 때와 같은 식이다. 보이는 높이만 바꾸고, 냄새 계산은 원래 지형으로 한 것이다
const EDGE_RAMP = 700;
const rampH = (h, base, d) => { let t = Math.min(1, d / EDGE_RAMP); t = t * t * (3 - 2 * t); return base + (h - base) * t; };
const ALPHA = [0, 0, 95, 130, 160, 185];  // 0·1단계(1 OU 미만, 사람이 못 느끼는 농도)는 칠하지 않는다. 첫 화면 3D 지도와 같다
const BLUR = [1, 4, 6, 4, 1].map(v => v / 16), KEEP = 0.3;
const hexRGB = hex => { const h = String(hex).trim().replace("#", ""); return [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16) || 0); };
// 칸 단계(lv, 행 0 이 남쪽, 칸 번호 = 행 × nx + 열) → 투명도를 곱한 색(premultiplied) RGBA. cols[l] = [r, g, b](0~255)
function paintPM(lv, nx, ny, cols) {
  const n = nx * ny, a = new Float32Array(n * 4), t = new Float32Array(n * 4), b = new Float32Array(n * 4);
  for (let i = 0; i < n; i++) {
    const l = lv[i], al = ALPHA[l] || 0, k = al / 255, c = cols[l] || [0, 0, 0], j = i * 4;
    a[j] = c[0] * k; a[j + 1] = c[1] * k; a[j + 2] = c[2] * k; a[j + 3] = al;
  }
  const pass = (src, dst, dx, dy) => {
    for (let r = 0; r < ny; r++) for (let c = 0; c < nx; c++) {
      let v0 = 0, v1 = 0, v2 = 0, v3 = 0;
      for (let k = -2; k <= 2; k++) {
        const rr = Math.min(ny - 1, Math.max(0, r + k * dy)), cc = Math.min(nx - 1, Math.max(0, c + k * dx)), j = (rr * nx + cc) * 4, w = BLUR[k + 2];
        v0 += src[j] * w; v1 += src[j + 1] * w; v2 += src[j + 2] * w; v3 += src[j + 3] * w;
      }
      const i = (r * nx + c) * 4; dst[i] = v0; dst[i + 1] = v1; dst[i + 2] = v2; dst[i + 3] = v3;
    }
  };
  pass(a, t, 1, 0); pass(t, b, 0, 1);  // 가로로 한 번, 세로로 한 번
  for (let i = 0; i < n * 4; i++) b[i] = a[i] * KEEP + b[i] * (1 - KEEP);
  return b;
}
// 두 그림 p·q 를 u(0~1)만큼 섞는다. 투명도를 곱한 채로 섞어야 투명한 칸의 색이 번지지 않는다
function lerpPM(p, q, u) { const o = new Float32Array(p.length); for (let i = 0; i < p.length; i++) o[i] = p[i] + (q[i] - p[i]) * u; return o; }
// 섞은 그림을 텍스처 바이트(투명도로 다시 나눈 RGBA)로 쓴다
function mixTo(bytes, p, q, u) {
  for (let i = 0; i < bytes.length; i += 4) {
    const A = p[i + 3] + (q[i + 3] - p[i + 3]) * u, s = A > 0.5 ? 255 / A : 0;
    bytes[i] = Math.min(255, Math.round((p[i] + (q[i] - p[i]) * u) * s));
    bytes[i + 1] = Math.min(255, Math.round((p[i + 1] + (q[i + 1] - p[i + 1]) * u) * s));
    bytes[i + 2] = Math.min(255, Math.round((p[i + 2] + (q[i + 2] - p[i + 2]) * u) * s));
    bytes[i + 3] = Math.round(A);
  }
  return bytes;
}
// 건물 색을 그 칸 단계 색 쪽으로 물들이는 정도: 공장이 아닌 건물이 3단계 이상일 때만(첫 화면 3D 지도와 같다)
const tintOf = (l, kind) => (kind !== "factory" && l >= 3 ? 0.25 + 0.12 * (l - 3) : 0);
// 바람 화살표가 화면에서 가리킬 각도(도, 화면 위쪽에서 시계 방향). dir 은 불어오는 쪽(북 0 · 동 90), heading 은 카메라가 보는 방위
const arrowDeg = (dir, heading) => (((dir + 180 - heading) % 360) + 360) % 360;
// 동 이름표의 단계 글자. 바꾼 뒤를 볼 때 그 시각 단계가 바꾸기 전과 다르면 '3→2', 같거나 바꾸기 전을 볼 때는 단계 하나
const zoneTag = (shown, before, mode) => (mode === "after" && before != null && before !== shown
  ? { txt: `${before}→${shown}`, cls: shown < before ? "dn" : "up" } : { txt: String(shown), cls: "" });
// 지도 좌표(m) → 칸 번호. 계산 범위 밖이면 -1
const cellAt = (g, x, y) => { const c = Math.floor((x - g.x0) / g.res), r = Math.floor((y - g.y0) / g.res); return c >= 0 && c < g.nx && r >= 0 && r < g.ny ? r * g.nx + c : -1; };
// 동 이름표가 자리를 잡는 순서: 바꾼 뒤 단계가 달라진 동 → 단계가 높은 동 → 넓은 동. 앞의 동이 겹치지 않는 자리를 먼저 차지한다
const labelOrder = (zl, zb, area) => {
  const rank = i => (zb && zb[i] !== zl[i] ? 10 : 0) + zl[i];
  return zl.map((_, i) => i).sort((a, b) => rank(b) - rank(a) || (area[b] || 0) - (area[a] || 0));
};
// 이름표가 앞서 놓은 이름표·지도 위 표시와 겹치거나 칸 밖으로 나가면 비켜 본다: [옆으로 이름표 너비의 몇 배, 위아래로 몇 줄].
// 제자리 → 한 줄 위·아래 → 옆으로 반쯤 → 비스듬히 → 두 줄 위·아래 → 옆으로 한 칸(지도 모서리의 표·나침반 옆). 그래도 자리가 없으면 숨긴다
// (모든 동의 단계는 아래 그래프·동별 표에 있다)
const SHIFT = [[0, 0], [0, -1], [0, 1], [-0.55, 0], [0.55, 0], [-0.55, -1], [0.55, -1], [-0.55, 1], [0.55, 1], [0, -2], [0, 2],
  [1.05, 0], [-1.05, 0], [1.05, 1], [-1.05, 1], [1.05, -1], [-1.05, -1]];
// 잔잔할 때 피어오르는 연기(첫 화면 index.html 과 같은 값): 자리 둘레 RISE_R(m)에서 솟고, 단계별 입자 크기·오르는 속도 배율 RISE_K,
// 단계별로 입자가 나올 몫 W8, 자리 하나당 입자 RISE_PER 개(모두 NR 개까지)
const RISE_R = 60, RISE_PER = 250, NR = 5000;
const RISE_K = [0, 0, 0.6, 0.85, 1.1, 1.4];
const W8 = [0, 0, 1, 3, 7, 12];
// 지형 그물 꼭짓점 높이(h: 칸 높이, 남쪽 행부터). 꼭짓점 nx 개가 계산 범위 W 를 덮어 꼭짓점 c 는 X0 + c·W/(nx-1) 에 서고,
// 칸 c 의 가운데(X0 + (c+0.5)·칸 크기)와 가장자리에서 최대 반 칸 어긋난다. 그래서 꼭짓점 자리의 높이를 칸 가운데 값들에서 이어(양선형) 구한다.
// 칸 값을 꼭짓점에 그대로 세우면 높이가 가장자리로 갈수록 반 칸(20m)까지 옆에 선다(평균 1.2m·최대 15m 어긋남, 2026-12-16 고침)
function vertexHeights(h, nx, ny) {
  const out = new Float32Array(nx * ny), k = nx / (nx - 1), m = ny / (ny - 1);  // 꼭짓점 c 의 자리 = 칸 번호로 c·k − 0.5
  for (let r = 0; r < ny; r++) {
    const fr = Math.min(ny - 1, Math.max(0, r * m - 0.5)), r0 = Math.min(ny - 2, Math.floor(fr)), v = fr - r0;
    for (let c = 0; c < nx; c++) {
      const fc = Math.min(nx - 1, Math.max(0, c * k - 0.5)), c0 = Math.min(nx - 2, Math.floor(fc)), u = fc - c0, i = r0 * nx + c0;
      out[r * nx + c] = (h[i] * (1 - u) + h[i + 1] * u) * (1 - v) + (h[i + nx] * (1 - u) + h[i + nx + 1] * u) * v;
    }
  }
  return out;
}
// ---- 3D 도우미 끝 ----

// 처음 보기: 바로 위(0)에서 TILT(라디안)만큼 남쪽으로 기울여 북쪽을 본다. HOME_PAD = 동 이름표가 칸 가장자리에 잘리지 않게 비울 [왼쪽, 위, 오른쪽, 아래](px).
// 이름표는 그 동 자리 위에 서므로 위쪽을 조금 더 비운다
const TILT = 0.6, HOME_PAD = [46, 30, 46, 12];
// 이 너비(px)보다 좁은 지도는 동 이름표 글자를 조금 줄인다(host 에 small, 화면 CSS). 좁아도 동 이름이 모두 보이게 한다
const SMALL_W = 560;
// 둘레 대구 지도 그림(scripts/export_context.py): 한 변 CONTEXT_L(m) 정사각형, 가운데가 지도 좌표 (0, 0), 위가 북쪽, 가장자리 3km 는 점점 투명.
// FAR_RGB 는 그 가장자리의 평균 색(바깥 땅 색, 첫 화면과 같다). 두 지도가 한 번만 받는다. 받지 못하면 둘레 없이 전처럼 그린다
const CONTEXT_L = 28000, FAR_RGB = "rgb(185, 218, 167)";
let ctxWait = null, ctxFar = null;
const loadCtx = () => ctxWait || (ctxWait = new Promise(ok => {
  const im = new Image(); im.decoding = "async"; im.onload = () => ok(im); im.onerror = () => ok(null); im.src = "/data/context.webp";
}));
// 둘레 땅 그림: 투명한 가장자리를 바깥 땅 색으로 채운 2048 칸 그림(둘레는 멀리서만 보여 이만하면 된다)
const farCanvas = im => ctxFar || (ctxFar = (() => {
  const c = document.createElement("canvas"); c.width = c.height = 2048;
  const g = c.getContext("2d"); g.fillStyle = FAR_RGB; g.fillRect(0, 0, 2048, 2048); g.drawImage(im, 0, 0, 2048, 2048);
  return c;
})());

// host: 3D 를 그릴 빈 칸. opt = { D: data.js, zones: 동(화면의 동 단계와 같은 순서), sites: 배출원(sim.js), css: CSS 변수 읽기,
//       inset: 작은 그림으로 크게 볼 네모 { x0, y0, x1, y1, title }(없으면 두지 않는다), label: 지도 그림을 읽어 줄 글 }
// 돌려주는 것: show(그림) · home() · pickAt() · selectZone() · onView() · setView() · getView() · setPicking() · onPick() · pause() · resume() · snap(가로 px).
// snap: 리포트에 넣을 그림(2026-12-16 이건협 요청). 지금 보이는 3D 를 이름표·표·나침반까지 JPEG 한 장으로 돌려준다(Promise, 칸이 안 보이면 null).
// show 에 넘기는 그림은 public-sim.html frame3d() 가 만든다.
export function createSim3D(host, { D, zones, sites, css, inset, label }) {
  const M = D.meta, RES = M.res;
  const [X0, Y0, NX, NY] = M.nx ? [M.x0, M.y0, M.nx, M.ny] : [-M.L / 2, -M.L / 2, M.n, M.n];
  const W = NX * RES, H = NY * RES, X1 = X0 + W, Y1 = Y0 + H, CX = X0 + W / 2, CY = Y0 + H / 2, G = { x0: X0, y0: Y0, nx: NX, ny: NY, res: RES };
  // 땅 높이: 가장자리 띠는 낮은 땅 높이(하위 25%, BASE_H)로 서서히 내려 둘레에 깐 대구 지도와 이어지게 한다(rampH)
  const terr0 = D.terrain, BASE_H = [...terr0].sort((a, b) => a - b)[Math.floor(terr0.length * 0.25)];
  const terr = terr0.map((h, i) => { const r = Math.floor(i / NX), c = i % NX; return rampH(h, BASE_H, Math.min(r, c, NY - 1 - r, NX - 1 - c) * RES); });
  const SX = W / (NX - 1), SY = H / (NY - 1), vterr = vertexHeights(terr, NX, NY);  // vterr: 꼭짓점마다 그 자리의 땅 높이
  // 땅 높이(1.3배): 지형 그물의 꼭짓점(남쪽 행부터) 높이 사이를 이어 읽는다
  const zAt = (x, y) => {
    const fc = Math.min(NX - 1.001, Math.max(0, (x - X0) / SX)), fr = Math.min(NY - 1.001, Math.max(0, (y - Y0) / SY));
    const c = Math.floor(fc), r = Math.floor(fr), u = fc - c, v = fr - r, h = (rr, cc) => vterr[rr * NX + cc];
    return ((h(r, c) * (1 - u) + h(r, c + 1) * u) * (1 - v) + (h(r + 1, c) * (1 - u) + h(r + 1, c + 1) * u) * v) * EXAG;
  };
  const cols = [0, 1, 2, 3, 4, 5].map(l => (l ? hexRGB(css(`--l${l}`)) : [0, 0, 0]));
  const LC = cols.map(([r, g, b]) => new THREE.Color().setRGB(r / 255, g / 255, b / 255, THREE.SRGBColorSpace));

  // 왼쪽 위: 바꾸기 전·바꾼 뒤 표(「가정」 표시는 2026-12-16 윤가언 요청으로 뺐고 오른쪽 아래 글에 남는다), 그 아래 나침반(바람 화살표와 풍속). 왼쪽 아래: inset 작은 그림(자리는 화면 CSS 가 정한다)
  host.innerHTML = `<canvas role="img" aria-label="${label || "고른 시각의 냄새 확산 모양(3D, 가정)"}"></canvas><div class="lab3"></div>` +
    `<p class="ov3"><span class="t"></span></p>` +
    `<svg class="cmp3" viewBox="-40 -40 80 100" aria-hidden="true"><circle r="36"></circle><g class="n"><text y="-24">N</text></g>` +
    `<g class="arr"><line y1="20" y2="-14"></line><path d="M0,-27 L8,-12 L-8,-12 Z"></path></g><text class="calm" y="5" display="none">잔잔</text>` +
    `<rect x="-27" y="42" width="54" height="17" rx="8.5"></rect><text class="ws" y="51"></text></svg>` +
    (inset ? `<div class="in3" aria-hidden="true"><canvas></canvas><span>${inset.title || ""}</span></div>` : "") +
    `<p class="sc3">땅 높이 1.3배 · 건물은 상자 · 가정</p>`;  // 「처음 보기」 단추는 뺐다(2026-12-16 윤가언 요청)
  const canvas = host.querySelector("canvas"), labLayer = host.querySelector(".lab3"), ov3 = host.querySelector(".ov3"), ovText = host.querySelector(".ov3 .t");
  const arr = host.querySelector(".cmp3 .arr"), nMark = host.querySelector(".cmp3 .n"), calmMark = host.querySelector(".cmp3 .calm"), wsMark = host.querySelector(".cmp3 .ws");
  const cmpEl = host.querySelector(".cmp3"), inBox = host.querySelector(".in3"), inCv = inBox ? inBox.querySelector("canvas") : null;
  const scEl = host.querySelector(".sc3");

  // ---- 장면
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });  // WebGL 이 없으면 여기서 오류가 나고, 화면이 평면으로 되돌린다
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog(0xe6edf1, 16000, 42000);
  const camera = new THREE.PerspectiveCamera(45, 1, 10, 90000);
  const controls = new OrbitControls(camera, canvas);
  // 첫 화면 지도처럼: 왼쪽 버튼(한 손가락)으로 끌면 옮기고, 오른쪽·가운데 버튼(두 손가락)으로 돌리고 기울인다
  controls.mouseButtons = { LEFT: THREE.MOUSE.PAN, MIDDLE: THREE.MOUSE.ROTATE, RIGHT: THREE.MOUSE.ROTATE };
  controls.touches = { ONE: THREE.TOUCH.PAN, TWO: THREE.TOUCH.DOLLY_ROTATE };
  controls.screenSpacePanning = false; controls.enableDamping = true;
  controls.maxPolarAngle = 1.32; controls.minDistance = 300; controls.maxDistance = 26000;
  scene.add(new THREE.HemisphereLight(0xffffff, 0xe4e0d8, 1.6));
  const sun = new THREE.DirectionalLight(0xffffff, 1.4); sun.position.set(-1200, 2200, 900); scene.add(sun);

  // 바닥 그림: 밑그림 위에 예보하는 동을 밝게, 동 경계(평면 지도와 같은 색)를 긋는다. 그림 맨 윗줄이 북쪽 끝이다.
  // 밑그림은 둘레 대구 지도 그림의 계산 범위 부분이라 범위 안팎이 한 지도로 이어진다. 그 그림을 받기 전(받지 못했을 때)에는 옅은 회색 바탕에 물·강을 칠한다
  const GW = 2560, GH = Math.round(GW * H / W), gcv = document.createElement("canvas"); gcv.width = GW; gcv.height = GH;
  const gx = gcv.getContext("2d"), PX = x => (x - X0) / W * GW, PY = y => (Y1 - y) / H * GH;
  const ring = r => r.forEach(([x, y], i) => (i ? gx.lineTo(PX(x), PY(y)) : gx.moveTo(PX(x), PY(y))));
  const gBase = document.createElement("canvas"); gBase.width = GW; gBase.height = GH;  // 고른 동 테두리를 지울 때 되돌릴 바닥
  function paintGround(im) {
    if (im) { const k = im.width / CONTEXT_L; gx.drawImage(im, (X0 + CONTEXT_L / 2) * k, (CONTEXT_L / 2 - Y1) * k, W * k, H * k, 0, 0, GW, GH); }
    else { gx.fillStyle = "#e8eae5"; gx.fillRect(0, 0, GW, GH); }
    gx.fillStyle = im ? "rgba(255,255,255,.3)" : "#f7f8f6"; gx.beginPath();
    D.zones.forEach(z => [z.poly, ...(z.holes || []), ...(z.more || [])].forEach(r => { ring(r); gx.closePath(); }));
    gx.fill("evenodd");
    if (!im) {
      gx.fillStyle = "#d6e6ef"; (D.water || []).forEach(w => { gx.beginPath(); ring(w.poly); gx.closePath(); gx.fill(); });
      gx.strokeStyle = "#b9d3e2"; gx.lineWidth = 4; (D.river || []).forEach(([[x0, y0], [x1, y1]]) => { gx.beginPath(); gx.moveTo(PX(x0), PY(y0)); gx.lineTo(PX(x1), PY(y1)); gx.stroke(); });
    }
    gx.strokeStyle = "rgba(27,36,48,.45)"; gx.lineWidth = 2.5;  // 강·산단에 잘려 떨어진 덩어리(more)도 긋는다
    D.zones.forEach(z => [z.poly, ...(z.more || [])].forEach(r => { gx.beginPath(); ring(r); gx.closePath(); gx.stroke(); }));
    gBase.getContext("2d").drawImage(gcv, 0, 0);
  }
  paintGround(null);
  const gtex = new THREE.CanvasTexture(gcv); gtex.colorSpace = THREE.SRGBColorSpace; gtex.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());

  // 땅: 꼭짓점 NX × NY 개(남쪽 행부터 한 행 NX 개), 높이는 꼭짓점 자리의 땅 높이(vterr). 그물 행은 북쪽부터라 뒤집어 읽는다. 화면 좌표는 x 동, -z 북
  const geo = new THREE.PlaneGeometry(W, H, NX - 1, NY - 1); geo.rotateX(-Math.PI / 2);
  { const p = geo.attributes.position; for (let i = 0; i < p.count; i++) p.setY(i, vterr[(NY - 1 - Math.floor(i / NX)) * NX + i % NX] * EXAG); }
  geo.computeVertexNormals(); geo.translate(CX, 0, -CY);
  const ground = new THREE.Mesh(geo, new THREE.MeshLambertMaterial({ map: gtex })); scene.add(ground);

  // 계산 범위 밖 둘레: 둘레 대구 지도 그림을 낮은 땅 높이에 평평하게 깐다(계산 범위 자리는 비운다). 그 밖은 지평선까지 바깥 땅 색.
  // 보여 주기만 하고 냄새 계산·동 단계에는 쓰지 않는다. 바깥 땅은 깊이를 남기지 않고 먼저 그려 둘레 그림과 번갈아 깜빡이지 않게 한다
  const farGround = new THREE.Mesh(new THREE.PlaneGeometry(CONTEXT_L * 15, CONTEXT_L * 15).rotateX(-Math.PI / 2),
    new THREE.MeshLambertMaterial({ color: new THREE.Color(FAR_RGB), depthWrite: false }));
  farGround.position.y = BASE_H * EXAG - 3; farGround.renderOrder = -2; scene.add(farGround);
  const fShape = new THREE.Shape([[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) => new THREE.Vector2(a * CONTEXT_L / 2, b * CONTEXT_L / 2)));
  fShape.holes.push(new THREE.Path([[X0, Y0], [X0, Y1], [X1, Y1], [X1, Y0]].map(([a, b]) => new THREE.Vector2(a, b))));
  const fGeo = new THREE.ShapeGeometry(fShape);
  { const p = fGeo.attributes.position, uv = fGeo.attributes.uv; for (let i = 0; i < p.count; i++) uv.setXY(i, p.getX(i) / CONTEXT_L + 0.5, p.getY(i) / CONTEXT_L + 0.5); }
  fGeo.rotateX(-Math.PI / 2);  // 그림의 y(북)가 화면 -z 로 간다
  const frame = new THREE.Mesh(fGeo, new THREE.MeshLambertMaterial());
  frame.position.y = BASE_H * EXAG - 0.5; frame.renderOrder = -1; frame.visible = false; scene.add(frame);
  loadCtx().then(im => {
    if (!im) return;
    paintGround(im); paintSel(); gtex.needsUpdate = true;
    const t = new THREE.CanvasTexture(farCanvas(im)); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
    frame.material.map = t; frame.material.needsUpdate = true; frame.visible = true;
    inDirty = true; kick();
  });

  // 냄새 단계 색: 땅 3m 위에 칸 그림을 덮는다(텍스처 0번 줄이 남쪽)
  const bytes = new Uint8Array(NX * NY * 4), otex = new THREE.DataTexture(bytes, NX, NY, THREE.RGBAFormat);
  otex.colorSpace = THREE.SRGBColorSpace; otex.magFilter = THREE.LinearFilter; otex.minFilter = THREE.LinearFilter; otex.needsUpdate = true;
  const og = geo.clone(); { const p = og.attributes.position; for (let i = 0; i < p.count; i++) p.setY(i, p.getY(i) + 3); }
  const odor = new THREE.Mesh(og, new THREE.MeshBasicMaterial({ map: otex, transparent: true, depthWrite: false }));
  odor.renderOrder = 2; scene.add(odor);

  // 건물 상자(data.js buildings: x, y, 너비, 깊이, 높이, 종류, 방향). 공장이 아닌 건물은 그 칸 단계가 3 이상이면 그 색으로 물든다
  const bl = D.buildings || [], NB = bl.length;
  const box = new THREE.BoxGeometry(1, 1, 1); box.translate(0, 0.5, 0);
  const bMesh = new THREE.InstancedMesh(box, new THREE.MeshLambertMaterial(), Math.max(1, NB)); bMesh.count = NB;
  const BASE = { factory: new THREE.Color(0x6c7480), house: new THREE.Color(0xf2eee6), apartment: new THREE.Color(0xfbfaf7) };
  const bCell = new Int32Array(NB), bKind = new Array(NB), m4 = new THREE.Matrix4(), q4 = new THREE.Quaternion(), YAX = new THREE.Vector3(0, 1, 0);
  const at3 = new THREE.Vector3(), sc3 = new THREE.Vector3(), tmp = new THREE.Color();
  bl.forEach(([x, y, w, d, h, k, a], i) => {
    // 밑동은 상자 바닥(네 모서리) 밑 땅 중 가장 낮은 곳보다 2m 아래(비탈에서 뜨지 않게), 지붕은 가운데 땅 + 높이 + 1m(전과 같음)
    const c = Math.cos(a || 0), s = Math.sin(a || 0); let lo = zAt(x, y);
    for (const [p, q] of [[1, 1], [-1, 1], [-1, -1], [1, -1]]) lo = Math.min(lo, zAt(x + p * w / 2 * c - q * d / 2 * s, y + p * w / 2 * s + q * d / 2 * c));
    const y0 = lo - 2, top = zAt(x, y) - 1 + h * BLD_K;
    m4.compose(at3.set(x, y0, -y), q4.setFromAxisAngle(YAX, a || 0), sc3.set(w, top - y0, d));
    bMesh.setMatrixAt(i, m4); bMesh.setColorAt(i, BASE[k] || BASE.house); bCell[i] = cellAt(G, x, y); bKind[i] = k;
  });
  scene.add(bMesh);

  // 처리 시설(점 배출원)은 짙은 기둥. 바꾼 뒤에 멈춘(0%) 시설은 옅게
  const postGeo = new THREE.CylinderGeometry(40, 40, 36, 20); postGeo.translate(0, 18, 0);
  const posts = sites.map(s => {
    if (s.kind !== "point") return null;
    const m = new THREE.Mesh(postGeo, new THREE.MeshLambertMaterial({ color: 0x1b2430, transparent: true }));
    m.position.set(s.x, zAt(s.x, s.y) - 2, -s.y); scene.add(m); return m;
  });

  // ---- 잔잔할 때 피어오르는 연기(첫 화면 index.html 의 risePts 와 같은 모양): 자리 둘레(RISE_R)에서 단계 색 입자가 초속 12~20m × 배율로 올라
  //      5~8초 뒤 사라지고, 오를수록 넓어지며 흐려지고 흰빛으로 바랜다(지도 크기에서 보이게 실제보다 높게 그린 것). 단계가 높을수록 굵고 높게 오른다
  const spr = document.createElement("canvas"); spr.width = spr.height = 64;
  { const s = spr.getContext("2d"), gr = s.createRadialGradient(32, 32, 0, 32, 32, 32); gr.addColorStop(0, "rgba(255,255,255,1)"); gr.addColorStop(1, "rgba(255,255,255,0)"); s.fillStyle = gr; s.fillRect(0, 0, 64, 64); }
  const rGeo = new THREE.BufferGeometry(), rPos = new Float32Array(NR * 3), rCol = new Float32Array(NR * 3), rT = new Float32Array(NR), rS = new Float32Array(NR),
    rLife = new Float32Array(NR), rAge = new Float32Array(NR), rVel = new Float32Array(NR);
  rGeo.setAttribute("position", new THREE.BufferAttribute(rPos, 3)); rGeo.setAttribute("color", new THREE.BufferAttribute(rCol, 3));
  rGeo.setAttribute("aT", new THREE.BufferAttribute(rT, 1)); rGeo.setAttribute("aS", new THREE.BufferAttribute(rS, 1));
  const rMat = new THREE.ShaderMaterial({  // 입자마다 크기·투명도를 바꾸려고 PointsMaterial 대신 쓴다(첫 화면과 같은 식)
    uniforms: { uScale: { value: 400 }, uMap: { value: new THREE.CanvasTexture(spr) } },
    vertexShader: `attribute float aT; attribute float aS; varying vec3 vC; varying float vA;
      uniform float uScale;
      void main() { vC = mix(color, vec3(0.92), aT * 0.55); vA = smoothstep(0.0, 0.08, aT) * (1.0 - smoothstep(0.45, 1.0, aT)) * 0.35;
        vec4 mv = modelViewMatrix * vec4(position, 1.0); gl_Position = projectionMatrix * mv;
        gl_PointSize = mix(35.0, 190.0, aT) * aS * uScale / -mv.z; }`,
    fragmentShader: `uniform sampler2D uMap; varying vec3 vC; varying float vA;
      void main() { float a = texture2D(uMap, gl_PointCoord).a * vA; if (a < 0.01) discard; gl_FragColor = vec4(vC, a); }`,
    vertexColors: true, transparent: true, depthWrite: false,
  });
  const risePts = new THREE.Points(rGeo, rMat);
  risePts.renderOrder = 3; risePts.frustumCulled = false; risePts.visible = false; scene.add(risePts);
  let riseCells = [], riseAcc = [], riseLv = [], riseN = 0, riseList = null, wind = { x: 0, y: 0 }, lastT = 0;
  const cellX = c => X0 + (c % NX + 0.5) * RES, cellY = c => Y0 + (Math.floor(c / NX) + 0.5) * RES;
  function cellsNear(px, py, R, fn) {  // 점에서 R(m) 안 칸마다 fn(칸)
    const r0 = Math.floor((py - Y0) / RES), c0 = Math.floor((px - X0) / RES), k = Math.ceil(R / RES);
    for (let r = r0 - k; r <= r0 + k; r++) for (let c = c0 - k; c <= c0 + k; c++) {
      if (r < 0 || c < 0 || r >= NY || c >= NX) continue;
      if (Math.hypot(X0 + (c + 0.5) * RES - px, Y0 + (r + 0.5) * RES - py) <= R) fn(r * NX + c);
    }
  }
  function spawnRise(i, mid) {
    if (!riseAcc.length || i >= riseN) { rPos[i * 3 + 1] = -9999; rLife[i] = 99; rAge[i] = 0; rT[i] = 0; return; }
    const r = Math.random() * riseAcc[riseAcc.length - 1];
    let lo = 0, hi = riseAcc.length - 1;
    while (lo < hi) { const m = (lo + hi) >> 1; if (riseAcc[m] < r) lo = m + 1; else hi = m; }
    const cell = riseCells[lo], x = cellX(cell) + (Math.random() - 0.5) * 8, y = cellY(cell) + (Math.random() - 0.5) * 8, l = riseLv[lo], k = RISE_K[l];
    rS[i] = k; rLife[i] = 5 + Math.random() * 3; rVel[i] = (12 + Math.random() * 8) * k; rAge[i] = mid ? Math.random() * rLife[i] : 0;  // mid: 처음엔 오르는 중간부터 보이게
    rT[i] = rAge[i] / rLife[i];
    rPos[i * 3] = x; rPos[i * 3 + 1] = zAt(x, y) + 1 + rAge[i] * rVel[i]; rPos[i * 3 + 2] = -y;
    rCol[i * 3] = LC[l].r; rCol[i * 3 + 1] = LC[l].g; rCol[i * 3 + 2] = LC[l].b;
  }
  const riseDirty = () => { for (const a of ["position", "color", "aT", "aS"]) rGeo.attributes[a].needsUpdate = true; };
  // list = [[x, y, 단계]…](없거나 비었으면 연기를 숨긴다), ws·dir = 실제 풍속·풍향(입자가 아주 조금 휜다)
  function setRise(list, ws, dir) {
    riseCells = []; riseAcc = []; riseLv = []; let s = 0;
    (list || []).forEach(([x, y, m]) => cellsNear(x, y, RISE_R, c => { s += W8[m] || 0; riseCells.push(c); riseAcc.push(s); riseLv.push(m); }));
    riseN = s > 0 ? Math.min(NR, RISE_PER * list.length) : 0;
    for (let i = 0; i < NR; i++) spawnRise(i, true);
    riseDirty(); risePts.visible = riseN > 0; lastT = 0;
    const to = (dir + 180) * Math.PI / 180; wind = { x: Math.sin(to) * (ws || 0), y: Math.cos(to) * (ws || 0) };
  }
  function stepRise(dt) {
    for (let i = 0; i < riseN; i++) {
      rAge[i] += dt;
      if (rAge[i] >= rLife[i]) { spawnRise(i); continue; }
      rT[i] = rAge[i] / rLife[i];
      rPos[i * 3 + 1] += rVel[i] * dt;
      const sway = 14 * rT[i];  // 오를수록 옆으로 흔들리며 퍼지고 바람에 조금 휜다
      rPos[i * 3] += (wind.x * 8 * rT[i] + (Math.random() - 0.5) * sway) * dt;
      rPos[i * 3 + 2] -= (wind.y * 8 * rT[i] + (Math.random() - 0.5) * sway) * dt;
    }
    riseDirty();
  }

  // ---- 이름표: 동 이름과 단계, 바꾼 배출원·새 배출원 글자. 배출원 글자를 먼저 놓고(겹쳐도 보인다), 동 이름표는 labelOrder 순서로
  //      겹치지 않는 자리를 찾는다. 자리가 없는 동은 숨긴다(모든 동의 단계는 아래 동별 표에 있다)
  const Z = zones.map(z => {
    const el = document.createElement("div"); el.className = "zl3"; el.innerHTML = `<i></i><span></span> <b></b>`; labLayer.appendChild(el);
    const [x, y] = z.labelAt; return { el, dot: el.children[0], nm: el.children[1], lv: el.children[2], x, y, z: zAt(x, y) + 40, w: 0, h: 0 };
  });
  Z.forEach((L, i) => { L.nm.textContent = zones[i].name; });
  const areas = zones.map(z => z.area || 0);
  let marks = [], order = Z.map((_, i) => i), selZ = null, RESV = [];
  const pv = new THREE.Vector3();
  // 동 이름표가 피할 자리: 왼쪽 위 표·나침반, 작은 그림, 아래쪽 설명 글(가운데 좌표와 크기, 둘레 3px 여유)
  function reserve() {
    const hb = host.getBoundingClientRect();
    RESV = [ov3, cmpEl, inBox, scEl].filter(Boolean).map(el => { const b = el.getBoundingClientRect();
      return { x: b.left - hb.left + b.width / 2, y: b.top - hb.top + b.height / 2, w: b.width + 6, h: b.height + 6 }; }).filter(b => b.w > 6);
  }
  function placeLabels() {
    const w = host.clientWidth, h = host.clientHeight, boxes = RESV.slice();
    // 비어 있고 칸 안(둘레 2px)에 다 들어가는 자리인가(x, y = 이름표 가운데)
    const free = (x, y, bw, bh) => x - bw / 2 >= 2 && x + bw / 2 <= w - 2 && y - bh / 2 >= 2 && y + bh / 2 <= h - 2 &&
      !boxes.some(b => Math.abs(b.x - x) * 2 < b.w + bw && Math.abs(b.y - y) * 2 < b.h + bh);
    const put = (L, force) => {
      pv.set(L.x, L.z, -L.y).project(camera);
      const sx = (pv.x + 1) / 2 * w, sy = (1 - pv.y) / 2 * h, inView = pv.z < 1 && sx > -30 && sx < w + 30 && sy > 0 && sy < h + 10;
      if (inView && !L.w) { L.w = L.el.offsetWidth; L.h = L.el.offsetHeight; }
      const at = ([dx, dy]) => [dx * L.w, dy * (L.h + 2)];
      let o = inView ? SHIFT.map(at).find(([ox, oy]) => free(sx + ox, sy - L.h / 2 + oy, L.w, L.h)) : undefined;
      if (o === undefined && force && inView) o = [0, 0];
      L.el.style.visibility = o === undefined ? "hidden" : "visible";
      if (o === undefined) return;
      const [ox, oy] = o;
      boxes.push({ x: sx + ox, y: sy - L.h / 2 + oy, w: L.w, h: L.h });
      L.el.style.transform = `translate(${(sx + ox - L.w / 2).toFixed(1)}px, ${(sy - L.h + oy).toFixed(1)}px)`;  // 글자 아래 가운데가 그 자리
    };
    marks.forEach(L => put(L, true));
    if (selZ != null) put(Z[selZ], true);  // 고른 동 이름표는 겹쳐도 보인다
    order.forEach(i => { if (i !== selZ) put(Z[i], false); });
  }
  // 바람 화살표와 북쪽 표시는 카메라가 도는 만큼 같이 돈다
  let windDir = 0;
  function turnCompass() {
    const heading = THREE.MathUtils.radToDeg(Math.atan2(controls.target.x - camera.position.x, camera.position.z - controls.target.z));
    arr.setAttribute("transform", `rotate(${arrowDeg(windDir, heading).toFixed(1)})`);
    nMark.setAttribute("transform", `rotate(${(-heading).toFixed(1)})`);
  }

  // ---- 그리기: 움직이거나 색이 바뀌는 동안만 그린다(가만히 있으면 쉬어 노트북 전기를 아낀다)
  const FLY_MS = 700;  // 고른 동으로 다가가는 시간
  let fly = null, raf = 0, alive = true, fade = null, cur = null, shown = new Float32Array(NX * NY * 4), tintLv = null;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const pmOf = new WeakMap();  // 같은 칸 단계 그림은 한 번만 칠한다
  const PM = lv => { if (!pmOf.has(lv)) pmOf.set(lv, paintPM(lv, NX, NY, cols)); return pmOf.get(lv); };
  const kick = () => { if (!raf && alive) raf = requestAnimationFrame(loop); };
  function tint(lv) {
    if (tintLv === lv) return; tintLv = lv;
    for (let i = 0; i < NB; i++) {
      const c = bCell[i], l = c < 0 ? 0 : lv[c], k = tintOf(l, bKind[i]);
      tmp.copy(BASE[bKind[i]] || BASE.house); if (k) tmp.lerp(LC[l], k);
      bMesh.setColorAt(i, tmp);
    }
    if (bMesh.instanceColor) bMesh.instanceColor.needsUpdate = true;
  }
  // ---- 같이 움직이기: 보는 자리(카메라 자리 p · 바라보는 땅 t)가 바뀌면 onView 로 알린다. 다른 지도가 준 자리는 setView 로 받는다
  let viewCb = null;
  const vP = new THREE.Vector3(), vT = new THREE.Vector3();
  // home: 처음 보기 그대로인가(그대로면 칸 크기가 바뀔 때 처음 보기를 다시 맞춘다)
  const getView = () => ({ p: camera.position.clone(), t: controls.target.clone(), home: atHome });
  function setView(v) {
    if (!v) return;
    fly = null; atHome = !!v.home; camera.position.copy(v.p); controls.target.copy(v.t); controls.update();
    vP.copy(camera.position); vT.copy(controls.target);  // 받은 자리는 되돌려 알리지 않는다
    kick();
  }
  // ---- 작은 그림(inset): 그 네모를 바로 위에서 북쪽이 위로 오게 본다(움직이지 않는다). 색·고른 동·크기가 바뀔 때만
  //      같은 장면을 그 크기로 한 번 더 그려 작은 칸에 옮긴다. 연기 입자는 넣지 않는다. 새로 놓은 배출원 자리(◆)는 그 위에 찍는다.
  //      자리 고르기 중(setPicking)에는 작은 그림이 커지고, 누른 자리(지도 좌표 m)를 onPick 으로 알린다. 이 네모 안에만 놓을 수 있다
  let inCam = null, inCtx = null, inDirty = true, VW = 1, VH = 1, inMarks = [], pickOn = false, pickCb = null;
  if (inset && inCv) {
    const hw = (inset.x1 - inset.x0) / 2, hh = (inset.y1 - inset.y0) / 2, icx = (inset.x0 + inset.x1) / 2, icy = (inset.y0 + inset.y1) / 2;
    inCam = new THREE.OrthographicCamera(-hw, hw, hh, -hh, 10, 30000);
    inCam.up.set(0, 0, -1); inCam.position.set(icx, 12000, -icy); inCam.lookAt(icx, 0, -icy);
    inCtx = inCv.getContext("2d");
  }
  function drawInset() {
    const cw = inCv.clientWidth, ch = inCv.clientHeight, pr = renderer.getPixelRatio(), main = renderer.domElement;
    if (!cw || !ch || cw > VW || ch > VH) return;
    const dw = Math.floor(cw * pr), dh = Math.floor(ch * pr);
    if (inCv.width !== dw || inCv.height !== dh) { inCv.width = dw; inCv.height = dh; }
    const rv = risePts.visible; risePts.visible = false;
    renderer.setViewport(0, 0, cw, ch); renderer.render(scene, inCam);  // 큰 그림 칸의 왼쪽 아래에 그렸다가 옮긴다(바로 뒤에 큰 그림을 다시 그린다)
    inCtx.clearRect(0, 0, dw, dh); inCtx.drawImage(main, 0, main.height - dh, dw, dh, 0, 0, dw, dh);
    risePts.visible = rv; renderer.setViewport(0, 0, VW, VH);
    const s = 6 * pr;
    inMarks.forEach(m => {
      const px = (m.x - inset.x0) / (inset.x1 - inset.x0) * dw, py = (inset.y1 - m.y) / (inset.y1 - inset.y0) * dh;
      if (px < 0 || py < 0 || px > dw || py > dh) return;
      inCtx.beginPath(); inCtx.moveTo(px, py - s); inCtx.lineTo(px + s, py); inCtx.lineTo(px, py + s); inCtx.lineTo(px - s, py); inCtx.closePath();
      inCtx.fillStyle = m.on ? "#c2410c" : "#fff"; inCtx.fill(); inCtx.lineWidth = 2 * pr; inCtx.strokeStyle = "#c2410c"; inCtx.stroke();
    });
  }
  if (inBox) inBox.addEventListener("click", e => {
    if (!pickOn || !pickCb) return;
    const b = inCv.getBoundingClientRect(), u = (e.clientX - b.left) / b.width, v = (e.clientY - b.top) / b.height;
    if (u >= 0 && u <= 1 && v >= 0 && v <= 1) pickCb(inset.x0 + u * (inset.x1 - inset.x0), inset.y1 - v * (inset.y1 - inset.y0));
  });
  function setPicking(on) {
    pickOn = !!on && !!inBox; host.classList.toggle("picking", pickOn);
    inDirty = true; reserve(); kick();
  }
  function loop(now) {
    raf = 0;
    if (fly) {  // 고른 동으로 다가가기: 보는 방향은 그대로 두고 자리와 거리만 바꾼다
      const u = Math.min(1, (now - fly.t0) / FLY_MS), e = u * u * (3 - 2 * u);
      controls.target.lerpVectors(fly.t1, fly.t2, e); camera.position.lerpVectors(fly.p1, fly.p2, e);
      if (u >= 1) fly = null;
    }
    let busy = controls.update() || !!fly;  // 손을 뗀 뒤 천천히 멈추는 동안 true
    if (viewCb && (camera.position.distanceToSquared(vP) > 0.01 || controls.target.distanceToSquared(vT) > 0.01)) {
      vP.copy(camera.position); vT.copy(controls.target); viewCb(getView());
    }
    if (fade) {  // 두 그림 사이를 FADE_MS 동안 부드럽게 바꾼다. 건물 색은 절반쯤에서 바꾼다
      const u = Math.min(1, (now - fade.t0) / FADE_MS), e = u * u * (3 - 2 * u);
      fade.e = e; mixTo(bytes, fade.from, fade.to, e); otex.needsUpdate = true; inDirty = true;
      if (e >= 0.5) tint(fade.lv);
      if (u >= 1) { shown = fade.to; fade = null; } else busy = true;
    }
    if (riseN && !reduce) {  // 잔잔한 시각을 보는 동안만 연기를 움직이며 계속 그린다
      const dt = lastT ? Math.min(0.1, (now - lastT) / 1000) : 0; lastT = now;
      stepRise(dt); busy = true;
    }
    if (inCam && inDirty) { inDirty = false; drawInset(); }
    renderer.render(scene, camera); placeLabels(); turnCompass();
    if (busy) kick();
  }
  controls.addEventListener("change", kick);
  controls.addEventListener("start", () => { fly = null; atHome = false; });  // 끌기 시작하면 다가가기를 멈춘다
  // 휠 줌은 직접 한다. three.js r160 OrbitControls 의 휠 줌은 화면 배율에 따라 한 번에 끝까지 가 버린다(첫 화면 index.html 과 같은 방법)
  host.addEventListener("wheel", e => {
    if (e.target !== canvas) return;
    e.preventDefault(); e.stopPropagation();
    const px = Math.min(600, Math.abs(e.deltaY) * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 100 : 1));
    const s = Math.pow(0.95, px / (100 * Math.max(1, Math.floor(devicePixelRatio || 1))));
    if (!e.deltaY || !(s > 0 && s <= 1)) return;
    const off = camera.position.clone().sub(controls.target), r = off.length();
    const nr = THREE.MathUtils.clamp(e.deltaY < 0 ? r * s : r / s, controls.minDistance, controls.maxDistance);
    if (r > 0) camera.position.copy(controls.target).addScaledVector(off, nr / r);
    atHome = false; kick();
  }, { capture: true, passive: false });
  function fit() {
    const w = host.clientWidth, h = host.clientHeight;
    if (!w || !h) return;
    const grew = w !== VW || h !== VH, sm = w < SMALL_W;
    if (host.classList.contains("small") !== sm) { host.classList.toggle("small", sm); Z.forEach(L => { L.w = 0; }); }  // 좁은 지도는 이름표 글자를 줄인다(크기를 다시 잰다)
    renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
    rMat.uniforms.uScale.value = renderer.domElement.height / 2;  // 연기 입자 크기의 원근(첫 화면과 같은 식)
    VW = w; VH = h; inDirty = true; reserve();
    if (grew && atHome) home();  // 처음 보기 그대로면 새 크기에 맞춰 다시 잡는다
  }
  new ResizeObserver(() => { fit(); kick(); }).observe(host);
  // 처음 보기(2026-12-15 이찬영 요청): 동 이름표 자리(동마다 하나)를 모두 담고, 3D 가 잘 보이게 북쪽이 위로 오게 TILT 만큼 기울여 본다.
  // 이름표가 칸 밖으로 잘리지 않게 둘레(HOME_PAD)를 비운다. 그 안에 꼭 들어가는 거리를 찾고, 이름표 자리 덩어리가 칸 가운데 오도록
  // 바라보는 땅을 옮기기를 몇 번 되풀이한다
  let atHome = true;
  const HP = Z.map(L => new THREE.Vector3(L.x, L.z, -L.y)), DIR = new THREE.Vector3(0, Math.cos(TILT), Math.sin(TILT));
  const flat = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0), hitP = new THREE.Vector3();
  function home() {
    const w = host.clientWidth, h = host.clientHeight;
    if (!w || !h) return;
    const [pl, pt, pr, pb] = HOME_PAD, lx0 = -1 + 2 * pl / w, lx1 = 1 - 2 * pr / w, ly0 = -1 + 2 * pb / h, ly1 = 1 - 2 * pt / h;
    let tx = 0, ty = 0, r = controls.maxDistance;
    { const xs = HP.map(p => p.x), ys = HP.map(p => -p.z); tx = (Math.min(...xs) + Math.max(...xs)) / 2; ty = (Math.min(...ys) + Math.max(...ys)) / 2; }
    const place = d => {
      controls.target.set(tx, zAt(tx, ty), -ty); camera.position.copy(controls.target).addScaledVector(DIR, d);
      camera.lookAt(controls.target); camera.updateMatrixWorld();
    };
    const ext = () => { const e = [Infinity, -Infinity, Infinity, -Infinity];
      HP.forEach(p => { pv.copy(p).project(camera); e[0] = Math.min(e[0], pv.x); e[1] = Math.max(e[1], pv.x); e[2] = Math.min(e[2], pv.y); e[3] = Math.max(e[3], pv.y); });
      return e; };
    const groundAt = (x, y) => { ndc.set(x, y); ray.setFromCamera(ndc, camera); flat.constant = -controls.target.y; return ray.ray.intersectPlane(flat, hitP) ? { x: hitP.x, y: -hitP.z } : null; };
    for (let k = 0; k < 4; k++) {
      let lo = controls.minDistance, hi = controls.maxDistance;
      for (let i = 0; i < 26; i++) { const d = (lo + hi) / 2; place(d); const [a, b, c, e] = ext(); if (a >= lx0 && b <= lx1 && c >= ly0 && e <= ly1) hi = d; else lo = d; }
      r = hi; place(r);
      const [a, b, c, e] = ext(), g1 = groundAt((a + b) / 2, (c + e) / 2), g0 = groundAt((lx0 + lx1) / 2, (ly0 + ly1) / 2);
      if (!g1 || !g0) break;
      tx += g1.x - g0.x; ty += g1.y - g0.y;
    }
    place(r); fly = null; controls.update(); atHome = true; kick();
  }
  // ---- 동 고르기(동별 표와 잇기): 바닥에 그 동 테두리를 굵게 긋고, 이름표를 늘 보이게 하고, 그 동이 칸에 들어오게 다가간다.
  //      i 가 null 이면 풀기만 하고 자리는 그대로 둔다. go 가 false 면 다가가지 않는다(같이 움직이는 다른 지도가 다가가면 따라온다)
  function paintSel() {
    gx.drawImage(gBase, 0, 0);
    if (selZ != null) {
      const z = zones[selZ], rings = [z.poly, ...(z.more || [])];
      gx.fillStyle = "rgba(29,90,120,.10)"; gx.beginPath(); rings.forEach(r => { ring(r); gx.closePath(); }); gx.fill("evenodd");
      gx.strokeStyle = "#1d5a78"; gx.lineWidth = 9; rings.forEach(r => { gx.beginPath(); ring(r); gx.closePath(); gx.stroke(); });
    }
    gtex.needsUpdate = true; inDirty = true;
  }
  function selectZone(i, go = true) {
    selZ = i == null ? null : i;
    paintSel();
    if (selZ != null && go) {
      const z = zones[selZ], xs = [], ys = []; [z.poly, ...(z.more || [])].forEach(r => r.forEach(([x, y]) => { xs.push(x); ys.push(y); }));
      const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys), cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
      const half = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)), span = Math.max(y1 - y0, (x1 - x0) / Math.max(camera.aspect, 1e-3));
      const r = THREE.MathUtils.clamp(span * 1.6 / 2 / half, controls.minDistance * 3, controls.maxDistance);  // 동 둘레가 조금 보이게 1.6배
      const t2 = new THREE.Vector3(cx, zAt(cx, cy), -cy), off = camera.position.clone().sub(controls.target).normalize().multiplyScalar(r);
      fly = { t0: performance.now(), t1: controls.target.clone(), t2, p1: camera.position.clone(), p2: t2.clone().add(off) }; atHome = false;
      if (reduce) { controls.target.copy(fly.t2); camera.position.copy(fly.p2); fly = null; }
    }
    Z.forEach((L, k) => L.el.classList.toggle("sel", k === selZ));
    kick();
  }
  // 화면 점(clientX, clientY)이 가리키는 땅 자리(지도 좌표 m). 땅 밖이면 null. 배출원 자리 고르기에 쓴다
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
  function pickAt(cx, cy) {
    const b = canvas.getBoundingClientRect();
    ndc.set((cx - b.left) / b.width * 2 - 1, -((cy - b.top) / b.height) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    const hit = ray.intersectObject(ground, false)[0];
    return hit ? { x: hit.point.x, y: -hit.point.z } : null;
  }
  fit(); home();
  vP.copy(camera.position); vT.copy(controls.target);  // 처음 자리는 알리지 않는다(두 지도가 같은 처음 보기로 시작한다)

  // f = { lv: 칠할 칸 단계(평면 지도와 같은 그림), mode: "after"|"before", zl: 보여 줄 동 단계(1~5), zb: 바꾸기 전 동 단계(바꾼 뒤를 볼 때), dir: 풍향,
  //       calm: 바람이 거의 없는 시각인가, rise: 피어오를 자리 [[x, y, 단계]…](잔잔할 때), ws: 실제 풍속, spd: 나침반 아래 풍속 글자,
  //       title: 왼쪽 위 표(바꾸기 전·바꾼 뒤), siteOn: 배출원별 그 시각 배율(평면 지도와 같다), marks: [{ x, y, txt, cls }] }
  function show(f) {
    windDir = f.dir;
    arr.setAttribute("display", f.calm ? "none" : "inline"); calmMark.setAttribute("display", f.calm ? "inline" : "none");  // 잔잔하면 화살표 대신 '잔잔'
    if ((f.rise || null) !== riseList) { riseList = f.rise || null; setRise(riseList, f.ws, f.dir); }
    if (f.lv !== cur) {
      const to = PM(f.lv);
      if (!cur || reduce) { mixTo(bytes, to, to, 1); otex.needsUpdate = true; shown = to; fade = null; tint(f.lv); }
      else fade = { from: fade ? lerpPM(fade.from, fade.to, fade.e || 0) : shown, to, lv: f.lv, t0: performance.now(), e: 0 };
      cur = f.lv;
    }
    order = labelOrder(f.zl, f.zb, areas);
    Z.forEach((L, i) => {
      const t = zoneTag(f.zl[i], f.zb ? f.zb[i] : null, f.mode);
      L.dot.style.background = `var(--l${Math.max(1, f.zl[i])})`;
      if (L.lv.textContent !== t.txt) { L.lv.textContent = t.txt; L.w = 0; }
      L.el.className = `zl3 ${t.cls}${i === selZ ? " sel" : ""}`;
    });
    posts.forEach((m, j) => { if (!m) return; const on = f.siteOn ? f.siteOn[j] : 1; m.material.opacity = on ? 1 : 0.3; });
    marks.forEach(L => L.el.remove());
    inMarks = (f.marks || []).filter(m => /\badd\b/.test(m.cls || "")).map(m => ({ x: m.x, y: m.y, on: !/\boff\b/.test(m.cls) }));
    marks = (f.marks || []).map(m => {
      const el = document.createElement("div"); el.className = `mk3 ${m.cls || ""}`; el.textContent = m.txt; labLayer.appendChild(el);
      return { el, x: m.x, y: m.y, z: zAt(m.x, m.y) + 60, w: 0, h: 0 };
    });
    wsMark.textContent = f.spd || "";
    if (ovText.textContent !== (f.title || "") || ov3.classList.contains("after") !== (f.mode === "after")) {
      ovText.textContent = f.title || ""; ov3.className = `ov3 ${f.mode || ""}`; reserve();
    }
    inDirty = true; kick();
  }
  // 리포트에 넣을 그림(2026-12-16 이건협 요청): 방금 그린 WebGL 그림 위에 HTML 로 띄운 이름표·배출원 글자·왼쪽 위 표·아래 설명 글을 화면과 같은 자리·CSS 로 그리고,
  // 나침반(SVG)은 계산된 색을 붙여 그림으로 옮긴다. 그린 바로 뒤에 읽어야 WebGL 그림이 비지 않는다
  async function snap(w = 640) {
    const hw = host.clientWidth, hh = host.clientHeight;
    if (!hw || !hh) return null;
    renderer.render(scene, camera); placeLabels(); turnCompass();
    const k = w / hw, o = document.createElement("canvas"); o.width = w; o.height = Math.round(hh * k);
    const g = o.getContext("2d"), hb = host.getBoundingClientRect();
    g.fillStyle = "#e6edf1"; g.fillRect(0, 0, o.width, o.height);
    g.drawImage(canvas, 0, 0, o.width, o.height);
    g.scale(k, k);
    const box = el => { const b = el.getBoundingClientRect(); return { x: b.left - hb.left, y: b.top - hb.top, w: b.width, h: b.height }; };
    const pill = (el, parts) => {
      const cs = getComputedStyle(el), b = box(el);
      if (cs.visibility === "hidden" || cs.display === "none" || !b.w) return;
      g.beginPath(); g.roundRect(b.x, b.y, b.w, b.h, Math.min(parseFloat(cs.borderTopLeftRadius) || 0, b.h / 2));
      if (cs.backgroundColor !== "rgba(0, 0, 0, 0)") { g.fillStyle = cs.backgroundColor; g.fill(); }
      const bw = parseFloat(cs.borderTopWidth) || 0; if (bw) { g.lineWidth = bw; g.strokeStyle = cs.borderTopColor; g.stroke(); }
      g.textBaseline = "middle";
      (parts || [el]).forEach(e => {
        const c = getComputedStyle(e), eb = box(e);
        if (e.tagName === "I") { g.beginPath(); g.arc(eb.x + eb.w / 2, eb.y + eb.h / 2, eb.w / 2, 0, 7); g.fillStyle = c.backgroundColor; g.fill(); return; }
        g.font = `${c.fontWeight} ${c.fontSize} ${c.fontFamily}`; g.fillStyle = c.color;
        g.fillText(e.textContent, eb.x + (e === el ? (parseFloat(c.paddingLeft) || 0) + bw : 0), eb.y + eb.h / 2);
      });
    };
    [...labLayer.children].forEach(el => pill(el, el.classList.contains("zl3") ? [...el.children] : null));
    pill(ovText); pill(scEl);
    try {
      const cb = box(cmpEl), svg = cmpEl.cloneNode(true), dst = svg.querySelectorAll("*");
      cmpEl.querySelectorAll("*").forEach((e, i) => { const c = getComputedStyle(e);
        ["fill", "stroke", "stroke-width", "font-size", "font-weight", "font-family", "text-anchor", "dominant-baseline"].forEach(p => dst[i].style.setProperty(p, c.getPropertyValue(p))); });
      svg.setAttribute("xmlns", "http://www.w3.org/2000/svg"); svg.setAttribute("width", cb.w); svg.setAttribute("height", cb.h);
      const img = new Image(); img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new XMLSerializer().serializeToString(svg));
      await img.decode(); g.drawImage(img, cb.x, cb.y, cb.w, cb.h);
    } catch { /* 나침반을 못 옮기면 빼고 준다 */ }
    return o.toDataURL("image/jpeg", 0.8);
  }
  return {
    show, home, pickAt, selectZone, setView, getView, setPicking, snap,
    onView(cb) { viewCb = cb; },
    onPick(cb) { pickCb = cb; },
    pause() { alive = false; if (raf) cancelAnimationFrame(raf); raf = 0; },
    resume() { alive = true; lastT = 0; fit(); kick(); },
  };
}

// 숨길 캐릭터가 제보 자리에 나타나는 연출(제보 화면 왼쪽 3D 지도, index.html?embed&pick). 첫 화면에서는 고른 동을 설명한다(index.html sayZone, 동작은 그 동의 단계에 따라 zoneAct 가 고른다).
// 그림: /brand/mascot/{wave,idle,blow,thank,pop}.webp — 탐정 마스코트 포즈 5장이다. wave(손 흔들기)·idle(대기)은 포즈 시트
// (brand/숨길 마스코트 탐정 포즈 시트-3.png)의 왼쪽 위·왼쪽 가운데 칸, blow(후~)·thank(꾸벅 인사)·pop(두 팔을 든 모습)은
// brand/mascot/detective-{smell,thank,cheer}.png 에서 캐릭터만 잘라 머리 크기를 맞췄다(blow 는 그림에 있던 냄새·움직임 선을 뺐다).
// 다섯 장 모두 같은 크기(240×320)이고 발 가운데가 그림 가로 한가운데·같은 바닥선이라 포즈를 바꿔도 발이 제자리에 있다.
// 캐릭터와 말풍선은 한 상자(.mbuddy) 안에 있어서 지도를 돌리거나 확대해도 떨어지지 않고 함께 움직인다.
//
// 상황 세 가지(pickScene):
//   A 제보 자리에 이미 예측 흐름이 지나감(1명부터) → 등장 → 꾸벅 인사·하트 → 대기 → 퇴장. 흐름이 한 번 반짝인다. 예측은 바꾸지 않는다.
//   B 흐름이 없고 아직 반영 전(보류·확인 중) → 등장 → 손 흔들기 → 대기 → 퇴장.
//   C 이번 제보가 지도에 반영됨(같은 동 30분 안 믿을 만한 제보 3명이면 반영) → 등장 → 바람 쪽으로 "후~" → 대기 → 퇴장. 부는 순간 바뀐 흐름이 퍼진다.
// 반영된 내 제보(첫 화면, index.html sayMine): 내 제보가 예보에 반영돼 있는 동안 지도를 열면, 그 동에서 반영된 자리들의 가운데에
//   새 그림(pop.webp, 두 팔을 든 모습) 한 장으로 뿅 나타나 → 콩콩 뛰고 → 대기 → 퇴장한다. 지도 색은 건드리지 않는다.
// 연출은 보여 주기만 한다. 제보 집계(progress.js)와 확산 계산 결과를 읽기만 하고 바꾸지 않는다.
// 제보 자리 좌표는 이 화면 안에서만 쓰고 저장하거나 보내지 않는다.

export const NEED = 3;       // 지도에 반영하는 기준(progress.js MIN 과 같다): 같은 동 30분 안 믿을 만한 제보를 낸 서로 다른 3명
export const FLOW_MIN = 2;   // 제보 자리와 둘레 한 칸(40m)의 예측이 2단계(약함) 이상이면 "흐름이 지나가는 곳"
export const CLIP = { appear: 0.6, idle: 1.5, wave: 1.0, blow: 1.0, thank: 1.2, pop: 1.0, disappear: 0.4 };  // 동작 길이(초, 가이드와 같다)
export const HOLD = { A: 2.4, B: 3.0, C: 2.4 };  // 말풍선을 읽을 수 있게 대기 동작을 이어 가는 시간(초)
export const TEXT = {
  A: "예측한 흐름이 맞다고 알려 주셔서 고마워요!",
  C: "제보로 악취 흐름을 반영했어요!",
  held: "제보 받았어요. 숨길이 내용을 확인한 뒤 흐름에 반영해요!",
  old: "제보 받았어요. 30분보다 전 냄새는 사람 수에 넣지 않아요.",
  // 반영된 내 제보(첫 화면). zone: 제보가 반영된 동 이름. 정확한 내 자리가 아니라 반영된 자리들의 가운데에 서므로 자리가 아닌 동을 말한다
  mine: zone => `제보가 ${zone || "이 동네"} 악취\u00a0예보에 반영됐어요!`,
  // "이 동에서"·"30분 안에"가 줄바꿈으로 갈라지지 않게 붙임 빈칸(\u00a0)을 쓴다
  left: n => `제보 받았어요. 30분\u00a0안에 이\u00a0동에서 ${n}명이 더 알려 주면 흐름에 반영해요!`,
};

// 단계 격자(levels, 한 행 nx칸, 행 우선)에서 cell 과 둘레 r칸 안의 가장 높은 단계. 행 수는 levels 길이에서 구한다(정사각형도 같다)
export function flowNear(levels, nx, cell, r = 1) {
  const ny = Math.floor(levels.length / nx), row = Math.floor(cell / nx), col = cell % nx;
  let m = 0;
  for (let dr = -r; dr <= r; dr++) for (let dc = -r; dc <= r; dc++) {
    const rr = row + dr, cc = col + dc;
    if (rr >= 0 && rr < ny && cc >= 0 && cc < nx) m = Math.max(m, levels[rr * nx + cc]);
  }
  return m;
}

// 어떤 연출을 할지 고른다. reflectedNow: 이번 제보로 반영됨(resident.js 가 기존 집계로 판단한 값).
// flowHere: 제보 자리에 예측 흐름이 지나감. alreadyOn: 그 동이 이미 지도에 반영돼 있음. count: 같은 동 30분 안 서로 다른 사람 수.
export function pickScene({ reflectedNow = false, flowHere = false, alreadyOn = false, count = 0, held = false, old = false, need = NEED } = {}) {
  if (reflectedNow) return { scene: "C", act: "blow", text: TEXT.C };
  if (flowHere || alreadyOn) return { scene: "A", act: "thank", text: TEXT.A };
  if (old) return { scene: "B", act: "wave", text: TEXT.old };  // 30분보다 전 냄새는 사람 수에 넣지 않는다
  if (held || count >= need) return { scene: "B", act: "wave", text: TEXT.held };  // 보류됐거나 사람이 모였는데 반영 전이면 숨길이 확인한다
  const left = Math.max(1, need - count);
  return { scene: "B", act: "wave", text: TEXT.left(left), left };
}

// 반영된 내 제보 캐릭터를 세울 자리. rows: 내 제보(progress.js row 모양: status, zone, handledAt ms), spots: 동마다 반영된 제보 자리 [[위도, 경도], …].
// 반영(applied)된 지 windowMs 안인 내 제보 가운데 가장 최근 것의 동에서, 반영된 자리들의 가운데를 돌려준다. 없으면 null.
// 서버가 내 제보의 자리를 따로 주지 않아 가운데를 쓴다. 계산만 하고 저장하거나 보내지 않는다.
export function mineSpot(rows, spots, now, windowMs) {
  const ok = o => o && o.status === "applied" && o.handledAt && now - o.handledAt < windowMs && ((spots || {})[o.zone] || []).length;
  const r = (rows || []).filter(ok).sort((a, b) => b.handledAt - a.handledAt)[0];
  if (!r) return null;
  const pts = spots[r.zone], mean = k => pts.reduce((t, q) => t + q[k], 0) / pts.length;
  return { zone: r.zone, lat: mean(0), lon: mean(1) };
}

// 첫 화면에서 동을 골랐을 때: 짙은 동(4단계 이상)은 "후~" 불고, 냄새가 거의 없는 동은 꾸벅 인사, 그 사이는 손을 흔든다
export const zoneAct = level => (level >= 4 ? "blow" : level <= 1 ? "thank" : "wave");

// 동작 순서: 등장 → 상황 동작 → 대기(반복) → 퇴장. repeat: 상황 동작과 대기를 되풀이하는 횟수. pose: 그 동작에 쓰는 그림(p.pose 를 주면 모든 동작에 그 그림 한 장)
const POSE_OF = { appear: "wave", wave: "wave", idle: "idle", blow: "blow", thank: "thank", pop: "pop", disappear: "idle" };
export function plan(p) {
  return [
    { clip: "appear", dur: CLIP.appear },
    ...Array.from({ length: p.repeat ?? 1 }, () => [{ clip: p.act, dur: CLIP[p.act] },
      { clip: "idle", dur: p.hold ?? HOLD[p.scene], loop: true }]).flat(),
    { clip: "disappear", dur: CLIP.disappear },
  ].map(q => ({ ...q, pose: p.pose || POSE_OF[q.clip] }));
}
export const total = p => plan(p).reduce((s, q) => s + q.dur, 0);

// ---------- 화면 연출. 지도의 그리기 루프가 매 화면 tick(dt)을 부른다(따로 그리기 루프나 WebGL 을 만들지 않는다).
// project(x, y) → { x, y, vis }: 지도 좌표(m)의 땅 위 점을 화면(px)으로. windDir(x, y) → { dx, dy }: 화면에서 바람이 불어 가는 쪽(단위 벡터), 바람이 거의 없으면 null.
// onFlow("shine" | "spread"): 흐름 반짝임·퍼짐을 지도에 부탁한다. onEnd(): 연출이 끝나거나 멈췄을 때.
const POSES = ["wave", "idle", "blow", "thank", "pop"];
const RATIO = 240 / 320;   // 그림 가로/세로
const TAIL = 0.35;         // 퇴장 뒤 반짝이가 사라질 때까지(초)
const BUBBLE_AT = 0.42;    // 말풍선 아래 끝 높이(캐릭터 키 비율). 꼬리가 얼굴 옆을 가리킨다
const GAP = 0.5;           // 발 가운데에서 말풍선까지(그림 가로 비율). 그림 끝에서 시작해 옆으로 뻗은 머리카락·돋보기를 가리지 않는다
const SWAP = 60;           // 첫 화면 설명: 말풍선 쪽을 바꾸기 전에 더 벗어나야 하는 거리(px)
const clamp01 = v => Math.max(0, Math.min(1, v));
const easeOut = p => 1 - (1 - p) ** 3;
const easeIn = p => p * p;
const back = p => { const c = 1.9; return 1 + (c + 1) * (p - 1) ** 3 + c * (p - 1) ** 2; };
const CSS = `
.mbuddy{position:absolute;left:0;top:0;width:0;height:0;pointer-events:none;z-index:5}
.mbuddy[hidden]{display:none}
.mbuddy *{pointer-events:none}
.mb-body{position:absolute;transform-origin:50% 100%}
.mb-body img{position:absolute;left:0;top:0;width:100%;height:100%;object-fit:contain;object-position:50% 100%;user-select:none;-webkit-user-drag:none}
.mb-shadow{position:absolute;border-radius:50%;background:radial-gradient(closest-side,rgba(24,32,48,.32),rgba(24,32,48,0))}
.mb-fx{position:absolute;left:0;top:0;width:0;height:0}
.mb-fx>*{position:absolute;left:0;top:0;opacity:0}
.mb-ripple{border-radius:50%;border:2.5px solid rgba(255,214,120,.95);box-shadow:0 0 8px rgba(255,196,80,.85),inset 0 0 6px rgba(255,220,140,.6)}
.mb-tick{width:4px;height:12px;border-radius:3px;background:#ffcf5a;box-shadow:0 0 6px rgba(255,196,70,.9)}
.mb-heart{width:18px;height:18px;filter:drop-shadow(0 0 4px rgba(255,140,170,.7))}
.mb-star{font-size:12px;line-height:1;color:#fff6cc;text-shadow:0 0 6px rgba(255,232,160,.95)}
.mb-swirl{width:58px;height:30px;overflow:visible;transform-origin:0 50%;filter:drop-shadow(0 0 3px rgba(150,210,255,.95))}
.mb-streak{width:16px;height:3px;border-radius:2px;background:rgba(220,240,255,.92);box-shadow:0 0 5px rgba(160,210,255,.9)}
.mb-bubble{position:absolute;left:0;top:0;box-sizing:border-box;width:max-content;padding:8px 12px;border-radius:16px;background:#fff;color:#2a3344;
  font-size:14px;line-height:1.45;font-weight:600;letter-spacing:-.01em;word-break:keep-all;text-align:center;white-space:pre-line;text-wrap:balance;
  box-shadow:0 4px 14px rgba(20,30,50,.22),0 1px 2px rgba(20,30,50,.12);opacity:0;transform-origin:0 100%}
.mb-bubble::before{content:"";position:absolute;left:-5px;bottom:12px;width:12px;height:12px;background:#fff;transform:rotate(45deg);border-radius:2px}
.mbuddy.mb-flip .mb-bubble{transform-origin:100% 100%}
.mbuddy.mb-flip .mb-bubble::before{left:auto;right:-5px}
.mbuddy.mb-top .mb-bubble{transform-origin:var(--tx) 100%}
.mbuddy.mb-top .mb-bubble::before{left:calc(var(--tx) - 6px);bottom:-5px}
`;
const HEART = `<svg class="mb-heart" viewBox="0 0 24 24" aria-hidden="true"><path fill="#ff8fae" d="M12 21s-7.5-4.6-9.6-9.2C.9 8.4 3 4.5 6.8 4.5c2.2 0 3.7 1.2 5.2 3 1.5-1.8 3-3 5.2-3 3.8 0 5.9 3.9 4.4 7.3C19.5 16.4 12 21 12 21z"/><ellipse cx="7.6" cy="8.6" rx="1.8" ry="1.2" fill="#fff" opacity=".7"/></svg>`;
const SWIRL = `<svg class="mb-swirl" viewBox="0 0 60 30" fill="none" stroke="#cfeaff" stroke-width="2.6" stroke-linecap="round" aria-hidden="true">
<path pathLength="1" d="M2 11C16 5 30 5 40 11c7 4 15-1 10-7-4-4-10 0-7 4"/><path pathLength="1" d="M4 18c15-2 30-2 46 1"/><path pathLength="1" d="M9 25c11-1 21-1 31 1"/></svg>`;

export function createBuddy({ stage, project, windDir = () => null, onFlow = () => {}, onEnd = () => {}, base = "/brand/mascot/" }) {
  if (!document.getElementById("mbuddy-css")) {
    const st = document.createElement("style"); st.id = "mbuddy-css"; st.textContent = CSS; document.head.appendChild(st);
  }
  const g = document.createElement("div"); g.className = "mbuddy"; g.hidden = true;
  g.setAttribute("role", "status"); g.setAttribute("aria-live", "polite");
  const shadow = document.createElement("i"); shadow.className = "mb-shadow";
  const body = document.createElement("div"); body.className = "mb-body";
  const img = {};
  POSES.forEach(n => {
    const im = new Image(); im.alt = ""; im.decoding = "async"; im.src = `${base}${n}.webp`; im.hidden = true;
    im.onerror = () => { im.onerror = null; im.src = "/brand/mascot/detective-intro.png"; };  // 그림을 못 받으면 기본 캐릭터 그림(탐정 소개 포즈)
    body.appendChild(im); img[n] = im;
  });
  const fxl = document.createElement("div"); fxl.className = "mb-fx";
  body.setAttribute("aria-hidden", "true"); fxl.setAttribute("aria-hidden", "true"); shadow.setAttribute("aria-hidden", "true");  // 화면 읽기에는 말풍선 글만
  const bubble = document.createElement("div"); bubble.className = "mb-bubble";
  g.append(shadow, body, fxl, bubble);
  stage.appendChild(g);
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;  // 움직임 줄이기 설정이면 흔들기·뛰기 없이 나타나고 사라진다
  const M = still ? 0 : 1;

  // side: 말풍선 자리. right(기본) · left(오른쪽이 모자랄 때) · top(양옆 다 모자랄 때 머리 위, 꼬리가 아래로)
  let on = false, at = null, T = 0, ph = [], ends = 0, items = [], events = [], pose = null, w = 0, h = 0, bw = 0, bh = 0, face = 1, last = null, side = "right", inside = false;

  function fx(cls, html, t0, dur, f) {  // html 이 있으면 그 그림(svg)을, 없으면 빈 div 를 cls 로 만든다
    let el = document.createElement("div");
    if (html) { el.innerHTML = html; el = el.firstElementChild; } else el.className = cls;
    fxl.appendChild(el); items.push({ el, t0, dur, f });
  }
  const put = (el, x, y, extra = "") => { el.style.transform = `translate(${x}px,${y}px) translate(-50%,-50%) ${extra}`; };

  function setPose(n) {
    if (n === pose) return;
    POSES.forEach(k => { img[k].hidden = k !== n; });
    img.blow.style.transform = face < 0 ? "scaleX(-1)" : "";
    pose = n;
  }

  function finish() {
    if (!on) return;
    on = false; g.hidden = true; fxl.replaceChildren(); items = []; events = []; pose = null; last = null;
    onEnd();
  }

  function play(x, y, choice) {
    if (on) finish();
    at = [x, y]; T = 0; on = true; side = "right";
    inside = !!choice.wide; g.style.zIndex = inside ? 7 : 5;  // 첫 화면 설명: 작은 지도에서도 다 보이게 지도 안쪽에 세운다
    h = stage.clientWidth < 520 ? 96 : 116; w = Math.round(h * RATIO);  // 키(px). 그림이 세로로 길어 보이는 넓이가 예전과 비슷하게 잡았다
    let t = 0; ph = plan(choice).map(q => { const s = { ...q, t0: t }; t += q.dur; return s; }); ends = t;
    const acts = ph.filter(q => q.clip === choice.act), dis = ph.at(-1);
    Object.assign(body.style, { left: `${-w / 2}px`, top: `${-h}px`, width: `${w}px`, height: `${h}px`, opacity: 0 });
    Object.assign(shadow.style, { left: `${-w * 0.27}px`, top: `${-w * 0.08}px`, width: `${w * 0.54}px`, height: `${w * 0.16}px` });
    // 바람 쪽(화면): 후~ 부는 쪽으로 캐릭터를 돌리고 바람 결을 그쪽으로 날린다. 바람이 거의 없으면 오른쪽
    const wd = windDir(x, y), ang = wd ? Math.atan2(wd.dy, wd.dx) : 0;
    face = wd && wd.dx < 0 ? -1 : 1;
    // 말풍선: 글을 넣고 크기를 잰다(캐릭터 오른쪽, 꼬리가 얼굴을 가리킨다)
    bubble.textContent = choice.text;
    bubble.style.maxWidth = `${stage.clientWidth < 520 ? (choice.wide ? 220 : 160) : choice.wide ? 300 : 190}px`;
    bubble.style.opacity = 0; g.hidden = false; g.style.transform = "translate(-9999px,-9999px)";
    bw = bubble.offsetWidth; bh = bubble.offsetHeight;

    // 효과(지도 위 캐릭터 둘레): 시작 시각(초) · 길이 · 그리기
    for (let i = 0; i < 2; i++) fx("mb-ripple", "", i * 0.18, 0.9, (e, el) => {
      el.style.width = `${w * 0.78}px`; el.style.height = `${w * 0.24}px`;
      put(el, 0, -2, `scale(${0.3 + 1.25 * easeOut(e)})`); el.style.opacity = 0.95 * (1 - e);
    });
    const ticks = (t0, x0, y0, spin) => [-1, 0, 1].forEach(k => fx("mb-tick", "", t0, 0.6, (e, el) => {
      const s = e < 0.35 ? back(e / 0.35) : 1, r = spin + k * 32, d = 5 * e;
      put(el, x0 + Math.sin(r * Math.PI / 180) * (8 + d), y0 - Math.cos(r * Math.PI / 180) * (8 + d), `rotate(${r}deg) scale(${s})`);
      el.style.opacity = e < 0.7 ? 1 : (1 - e) / 0.3;
    }));
    ticks(0.22, -0.5 * w, -0.86 * h, -40);   // 등장: 머리 왼쪽 위 반짝 표시
    ticks(0.3, 0.5 * w, -0.66 * h, 50);      //        손 쪽
    // 손 흔들기·하트 효과는 말풍선(오른쪽)에 가리지 않게 머리 위·왼쪽에 둔다
    for (const act of acts) {
    if (act.clip === "wave") { ticks(act.t0 + 0.1, -0.48 * w, -0.84 * h, -40); ticks(act.t0 + 0.55, -0.48 * w, -0.84 * h, -40); }
    if (act.clip === "pop") { ticks(act.t0 + 0.05, -0.5 * w, -0.8 * h, -40); ticks(act.t0 + 0.5, 0.5 * w, -0.8 * h, 40); }
    if (act.clip === "thank") {
      if (!inside) events.push({ t: act.t0, fn: () => onFlow("shine") });
      [0.05, 0.35, 0.65].forEach((d, k) => fx("mb-heart", HEART, act.t0 + d, 1.3, (e, el) => {
        const s = e < 0.3 ? back(e / 0.3) : 1 - 0.1 * e;
        const hx = side === "top" ? (-0.44 - 0.12 * k) * w : (0.08 - 0.16 * k) * w;  // 말풍선이 머리 위면 하트는 왼쪽으로
        put(el, hx + Math.sin(e * Math.PI * 2 + k) * 5 * M, -0.86 * h - 36 * easeOut(e) - 4 * k, `scale(${s * (1 - 0.18 * k)})`);
        el.style.opacity = e < 0.6 ? 1 : (1 - e) / 0.4;
      }));
    }
    if (act.clip === "blow") {
      if (!inside) events.push({ t: act.t0 + 0.3, fn: () => onFlow("spread") });  // 동 설명에서는 지도 색을 건드리지 않는다
      const mx = face * 0.14 * w, my = -0.48 * h, flipY = Math.abs(ang) > Math.PI / 2 ? -1 : 1;
      fx("mb-swirl", SWIRL, act.t0 + 0.28, 1.0, (e, el) => {
        const d = 8 + 34 * easeOut(e);
        el.style.transform = `translate(${mx + Math.cos(ang) * d}px,${my + Math.sin(ang) * d - 15}px) rotate(${ang}rad) scale(${0.55 + 0.45 * easeOut(Math.min(1, e * 2))},${flipY})`;
        el.querySelectorAll("path").forEach((p, i) => { p.style.strokeDasharray = "1"; p.style.strokeDashoffset = `${1 - clamp01(e * 2.4 - i * 0.18)}`; });
        el.style.opacity = e < 0.6 ? 1 : (1 - e) / 0.4;
      });
      for (let i = 0; i < 8; i++) {
        const off = ((i * 37) % 11 - 5) * 3.4, far = 70 + ((i * 53) % 9) * 10;
        fx("mb-streak", "", act.t0 + 0.32 + i * 0.07, 1.1, (e, el) => {
          const d = 14 + far * easeOut(e), px = -Math.sin(ang) * off, py = Math.cos(ang) * off;
          el.style.transform = `translate(${mx + Math.cos(ang) * d + px}px,${my + Math.sin(ang) * d + py}px) rotate(${ang}rad) scaleX(${0.6 + 0.8 * Math.sin(e * Math.PI)})`;
          el.style.opacity = 0.9 * Math.sin(e * Math.PI);
        });
      }
    }
    }
    for (let i = 0; i < 7; i++) {  // 퇴장: 반짝이며 사라진다
      const sx = ((i * 41) % 13 - 6) / 6 * 0.55 * w, sy = -(0.15 + ((i * 29) % 10) / 10 * 0.8) * h;
      fx("mb-star", "", dis.t0 + i * 0.04, 0.55, (e, el) => {
        put(el, sx, sy - 10 * e, `scale(${Math.sin(e * Math.PI) * (0.7 + (i % 3) * 0.25)})`);
        el.style.opacity = Math.sin(e * Math.PI);
      });
      items[items.length - 1].el.textContent = "✦";
    }
    tick(0);
  }

  function tick(dt) {
    if (!on) return;
    T += dt;
    while (events.length && events[0].t <= T) events.shift().fn();
    if (T >= ends + TAIL) return finish();
    const cur = ph.find(q => T < q.t0 + q.dur) || ph[ph.length - 1];
    const p = clamp01((T - cur.t0) / cur.dur);
    setPose(cur.pose);
    // 몸: 발끝을 축으로 늘었다 줄었다(sx, sy), 뛰기(ty, px), 기울기(rot, 도)
    let sx = 1, sy = 1, ty = 0, rot = 0, op = 1;
    if (cur.clip === "appear") {
      const s = back(p), sq = p > 0.62 ? 0.08 * Math.sin((p - 0.62) / 0.38 * Math.PI) * M : 0;
      sx = s * (1 + sq); sy = s * (1 - sq); ty = -18 * Math.sin(Math.min(1, p / 0.7) * Math.PI) * M; op = clamp01(p * 4);
    } else if (cur.clip === "wave") {
      const k = Math.sin(p * Math.PI * 5); rot = 7 * k * (1 - 0.3 * p) * M; ty = -2.5 * Math.abs(k) * M;
    } else if (cur.clip === "pop") {  // 콩콩 두 번 뛴다
      const k = Math.abs(Math.sin(p * Math.PI * 2)); ty = -9 * k * M; sy = 1 + 0.03 * k * M; sx = 1 - 0.015 * k * M;
    } else if (cur.clip === "thank") {
      const k = Math.abs(Math.sin(p * Math.PI * 2)); ty = 4 * k * M; sy = 1 - 0.035 * k * M; sx = 1 + 0.015 * k * M;
    } else if (cur.clip === "blow") {
      if (p < 0.3) { const e = easeOut(p / 0.3); sy = 1 + 0.05 * e * M; sx = 1 - 0.025 * e * M; rot = -3 * face * e * M; }
      else { const e = Math.sin(clamp01((p - 0.3) / 0.7) * Math.PI); sx = 1 + 0.045 * e * M; sy = 1 - 0.03 * e * M; rot = 5 * face * e * M; }
    } else if (cur.clip === "idle") {
      const k = Math.sin((T - cur.t0) / CLIP.idle * Math.PI * 2); sy = 1 + 0.022 * k * M; sx = 1 - 0.01 * k * M;
    } else {  // disappear
      const e = easeIn(p); sx = sy = 1 - 0.25 * e; ty = -10 * e * M; op = 1 - e;
    }
    if (T >= ends) op = 0;
    body.style.transform = `translateY(${ty}px) rotate(${rot}deg) scale(${sx},${sy})`;
    body.style.opacity = op;
    shadow.style.transform = `scale(${Math.max(0, Math.min(sx, 1.1))})`; shadow.style.opacity = op;
    // 말풍선: 등장 끝에 톡 튀어나오고 퇴장 때 캐릭터와 함께 사라진다
    const disT0 = ph.at(-1).t0;
    let bo = clamp01((T - 0.45) / 0.28), bs = 0.6 + 0.4 * back(bo);
    if (T >= disT0) { const q = clamp01((T - disT0) / CLIP.disappear); bo = 1 - q; bs = 1 - 0.2 * q; }
    bubble.style.opacity = bo;
    // 지도 위 자리: 매 화면 제보 자리를 화면 좌표로 옮긴다. 말풍선은 늘 캐릭터에 붙어 있고, 화면 밖으로 나가지 않게 자리만 바꾼다
    const s = project(at[0], at[1]), W = stage.clientWidth;
    if (inside) {
      const H = stage.clientHeight, r = W - 8 - GAP * w - bw, l = 8 + GAP * w + bw;  // x 가 r 이하면 말풍선이 오른쪽, l 이상이면 왼쪽에 들어간다
      // 지도가 날아가는 동안 좌우로 왔다 갔다 하지 않게 오른쪽으로 시작하고, 자리를 잡은 뒤 크게(SWAP) 벗어났을 때만 쪽을 바꾼다
      if (r < w / 2 + 4) side = "top";
      else if (T > 2 && side === "right" && s.x > Math.max(r, l) + SWAP) side = "left";
      else if (T > 2 && side === "left" && s.x < Math.min(r, l) - SWAP) side = "right";
      s.x = Math.max(side === "left" ? l : w / 2 + 4, Math.min(side === "right" ? r : W - w / 2 - 4, s.x));
      s.y = Math.min(H - 8, Math.max(s.y, Math.max(h, BUBBLE_AT * h + bh) + 8));
      s.vis = true;
    }
    g.style.display = s.vis ? "" : "none";
    g.style.transform = `translate3d(${s.x}px,${s.y}px,0)`;
    const [bx, by] = bubbleAt(s.x, W);
    g.classList.toggle("mb-flip", side === "left"); g.classList.toggle("mb-top", side === "top");
    bubble.style.transform = `translate(${bx}px,${by}px) scale(${bs})`;
    last = s.vis ? { x: s.x, y: s.y, bx, by } : null;
    // 효과
    items = items.filter(it => {
      const e = (T - it.t0) / it.dur;
      if (e < 0) { it.el.style.opacity = 0; return true; }
      if (e > 1) { it.el.remove(); return false; }
      it.f(e, it.el); return true;
    });
  }

  // 말풍선 왼쪽 위 모서리(캐릭터 발 기준 px). 오른쪽 → 왼쪽 → 머리 위 순서로 화면 안에 들어가는 자리를 고른다
  function bubbleAt(x, W) {
    const gap = GAP * w, y = -BUBBLE_AT * h - bh, fits = { right: x + gap + bw <= W - 6, left: x - gap - bw >= 6 };
    if (!inside && !fits[side]) side = fits.right ? "right" : fits.left ? "left" : "top";  // 지금 자리에 들어가면 그대로 둔다
    if (side === "right") return [gap, y];
    if (side === "left") return [-gap - bw, y];
    const left = Math.max(6 - x, Math.min(W - 6 - x - bw, -bw / 2));
    bubble.style.setProperty("--tx", `${Math.max(16, Math.min(bw - 16, -left))}px`);  // 꼬리는 캐릭터 머리를 가리킨다
    return [left, -h - 2 - bh];
  }

  // 지도 이름표가 캐릭터와 말풍선을 가리지 않게, 지금 차지한 화면 상자들 [x0, y0, x1, y1]
  function boxes() {
    if (!on || !last) return [];
    const { x, y, bx, by } = last;
    return [[x - w / 2, y - h, x + w / 2, y + 4], [x + bx - 4, y + by - 4, x + bx + bw + 4, y + by + bh + 4]];
  }

  return { play, tick, stop: finish, boxes, get active() { return on; }, get at() { return at; }, get time() { return T; } };
}

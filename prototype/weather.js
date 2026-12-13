// 날씨 연출(3D 지도 index.html): 보고 있는 시각의 기상청 자료대로 비·눈을 내리고 하늘에 구름을 띄운다.
// - 강수 형태(PTY): 0 없음, 1 비, 2 비 또는 눈, 3 눈, 4 소나기. 하늘 상태(SKY): 1 맑음, 3 구름 많음, 4 흐림.
// - 비·눈의 양: 앞으로 칸은 단기예보 1시간 강수량(pcp, mm)·신적설(sno, cm), 지금 칸은 서구 관측소 실측 지난 1시간 강수량(rn, mm).
//   양이 많을수록 빗줄기가 많고 굵고 빨리 떨어진다. 실측이 0mm 면 예보에 비가 있어도 내리지 않는다(실제로 잡히지 않았다).
//   양이 없는 자료(강수량 칸이 빠진 예보)만 강수 형태마다 정한 양(RATE_GUESS, 가정)을 쓴다.
// - 떨어지는 빠르기(실제 m/s):
//   비는 강수량 R(mm/h)에서 빗방울 크기를 구하고(Marshall·Palmer 1948 빗방울 분포 Λ = 4.1·R^-0.21 /mm 의 가운데 부피 지름 D0 = 3.67/Λ),
//   그 크기의 끝 속도를 쓴다(Atlas·Srivastava·Sekhon 1973, v = 9.65 − 10.3·e^(−0.6·D0) m/s). 보슬비 약 3m/s, 강한 비 약 6m/s.
//   눈은 눈송이 뭉치의 끝 속도 약 1m/s(Locatelli·Hobbs 1974 측정 0.4~1.2m/s 의 가운데쯤).
//   지도에서는 이 빠르기를 같은 배율로 키워 보여 준다(비와 눈, 보슬비와 장대비의 빠르기 비율은 실제와 같다).
// - 강수 세기 이름은 기상청 예보 용어(1시간 강수량 1~3mm 미만 약한 비, 3~15 보통 비, 15~30 강한 비, 30 이상 매우 강한 비)를 따른다.
// - 예보가 연결되지 않았거나 지난 기록이라 값이 없으면 아무것도 내리지 않는다(날씨를 지어내지 않는다).
// - 땅에 쌓인 눈·젖은 길은 자료가 없어 그리지 않는다.
// 지도 크기(카메라가 수백 m ~ 수십 km 떨어짐)에서 보이도록, 빗줄기는 카메라 둘레 상자 안에서 카메라 거리에 비례한 크기로 그린다.
// 상자 크기는 카메라 거리를 따라 끊김 없이 바뀐다. 떨어진 거리는 상자 크기에 대한 비율(uOff)로 쌓아, 확대·축소해도 빗줄기가 튀거나 깜빡이지 않는다.
// 빗줄기 자리는 땅에 묶여 있어 지도를 끌어도 화면을 따라오지 않는다(상자를 벗어난 줄기만 반대편으로 옮겨 온다).
// three.js 는 부르는 쪽(index.html)이 넘겨준다. 그래서 이 파일의 계산 함수는 node 로 바로 시험할 수 있다(tests/test_weather.py).

export const PTY_NAME = { 0: "없음", 1: "비", 2: "비 또는 눈", 3: "눈", 4: "소나기" };
export const COUNT = { rain: 9000, snow: 8000, mobile: 0.5 };  // 빗줄기·눈송이 최대 수, 좁은 화면(휴대폰)은 절반
// 양이 없는 자료에만 쓰는 시간당 양(가정): 비 mm, 눈 cm
export const RATE_GUESS = { 1: { rain: 2 }, 2: { rain: 1, snow: 0.5 }, 3: { snow: 0.5 }, 4: { rain: 10 } };
export const SNOW_FALL = 1.0;  // 눈송이 끝 속도(m/s)
const num = v => (typeof v === "number" && Number.isFinite(v) ? v : null);

// 시간표 한 칸 → 시간당 비(mm)·눈(cm)과 출처. 지금 칸(kind obs)은 실측, 앞으로 칸은 예보, 양 칸이 없으면 가정.
export function precipOf(row = {}) {
  const pty = num(row.pty) ?? 0;
  if (row.kind === "obs" && num(row.rn) !== null) {
    const r = row.rn;
    if (r <= 0) return { rain: 0, snow: 0, src: "실측" };
    return pty === 3 ? { rain: 0, snow: r / 10, src: "실측" } : pty === 2 ? { rain: r / 2, snow: r / 20, src: "실측" } : { rain: r, snow: 0, src: "실측" };
  }
  if (!pty) return { rain: 0, snow: 0, src: null };
  const g = RATE_GUESS[pty] || {}, pcp = num(row.pcp), sno = num(row.sno);
  const rain = pty === 3 ? 0 : pcp !== null && pcp > 0 ? pcp : g.rain || 0;
  const snow = pty === 1 || pty === 4 ? 0 : sno !== null && sno > 0 ? sno : g.snow || 0;
  const told = (pty === 3 ? sno : pcp) !== null && (pty === 3 ? sno : pcp) > 0;
  return { rain, snow, src: told ? "예보" : "가정" };
}

// 빗방울 가운데 부피 지름(mm)과 끝 속도(m/s). R 은 시간당 강수량(mm)
export function dropSize(R) {
  return 3.67 / (4.1 * Math.max(R, 0.05) ** -0.21);
}
export function rainFall(R) {
  return Math.max(0.5, 9.65 - 10.3 * Math.exp(-0.6 * dropSize(R)));
}

// 기상청 예보 용어로 비의 세기
export function rainWord(R) {
  return R >= 30 ? "매우 강한 비" : R >= 15 ? "강한 비" : R >= 3 ? "보통 비" : R >= 1 ? "약한 비" : R > 0 ? "보슬비" : "";
}

// 화면 글: "약한 비 · 1시간 2mm(예보)" 처럼. 내리지 않으면 빈 글
export function precipText(row = {}) {
  const p = precipOf(row);
  if (!p.rain && !p.snow) return row.kind === "obs" && num(row.rn) === 0 && num(row.pty) ? "관측소 실측 비 0mm" : "";
  const amt = x => (x < 1 ? (Math.round(x * 10) / 10).toString() : Math.round(x).toString());
  const parts = [];
  if (p.rain) parts.push(`${rainWord(p.rain)} 1시간 ${amt(p.rain)}mm`);
  if (p.snow) parts.push(`눈 1시간 ${amt(p.snow)}cm`);
  return `${parts.join(" · ")}(${p.src === "실측" ? "지난 1시간 실측" : p.src})`;
}

// 비(mm/h)·눈(cm/h)·강수 형태·하늘 상태 → 그림 값. 비·눈 양(0~1: 빗줄기 수), 빗방울 지름·떨어지는 빠르기, 구름 덮인 정도, 하늘 어두움.
export function weatherMix(pty, sky, rain = 0, snow = 0) {
  const p = num(pty) ?? 0, s = num(sky) ?? 0, R = num(rain) ?? 0, S = num(snow) ?? 0;
  const rainAmt = R > 0 ? Math.min(1, 0.15 + 0.85 * Math.log10(1 + R) / Math.log10(31)) : 0;
  const snowAmt = S > 0 ? Math.min(1, 0.2 + 0.8 * Math.log10(1 + 10 * S) / Math.log10(51)) : 0;
  const wet = Math.max(rainAmt, snowAmt);
  const cover = wet > 0 || p > 0 ? 0.95 : s === 4 ? 0.85 : s === 3 ? 0.5 : s === 1 ? 0.12 : 0;
  const dark = rainAmt > 0 ? 0.35 + 0.45 * rainAmt : snowAmt > 0 ? 0.2 + 0.2 * snowAmt : p > 0 ? 0.35 : s === 4 ? 0.3 : 0;
  return { rain: rainAmt, snow: snowAmt, drop: R > 0 ? dropSize(R) : 0, rainFall: R > 0 ? rainFall(R) : 0, snowFall: SNOW_FALL, cover, dark };
}

// 빗줄기 상자 높이(m): 카메라 거리를 그대로 따른다(아주 가까울 때만 64m 로 막는다)
export function boxLevel(r) {
  return Math.max(64, r);
}
// 입자마다 빠르기 배율. 1·1.25·1.5 세 가지라 쌓인 비율(uOff)을 4 로 나눈 나머지만 들고 있어도 자리가 이어진다
export const SPEEDS = [1, 1.25, 1.5], OFF_PERIOD = 4;

// 바람(m/s, 동·북) → 빗줄기·눈송이가 옆으로 흐르는 빠르기. fall 은 지도에서 떨어지는 빠르기, fallReal 은 실제 끝 속도(m/s).
// 실제로는 바람 빠르기만큼 옆으로 흐르므로, 옆 빠르기 : 떨어지는 빠르기 = 바람 : 끝 속도 로 맞춘다.
export function driftOf(wx, wy, fall, fallReal) {
  const k = Math.min(1.2, 1 / fallReal);  // 아주 센 바람에도 거의 눕지 않게 막는다
  return [wx * fall * k, -wy * fall * k];  // 화면 좌표: x 동, z 남(북은 -z)
}

// 구름 색: 시간대(phase)와 어두움(dark)에 따라 [밝은 쪽, 그늘 쪽] (0~1 RGB)
const CLOUD = {
  day: [[1, 1, 1], [0.79, 0.82, 0.85]], dawn: [[1, 0.93, 0.88], [0.78, 0.74, 0.76]],
  dusk: [[1, 0.88, 0.78], [0.72, 0.64, 0.64]], night: [[0.36, 0.39, 0.47], [0.17, 0.2, 0.26]],
};
const RAIN_COL = { day: [0.7, 0.76, 0.82], dawn: [0.72, 0.74, 0.78], dusk: [0.76, 0.73, 0.72], night: [0.56, 0.63, 0.72] };  // 밝은 땅과 어두운 하늘 양쪽에서 보이게 중간 밝기의 푸른 회색
const lerp3 = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
export function cloudColors(phase, dark) {
  const [lit, shade] = CLOUD[phase] || CLOUD.day, gray = [0.5, 0.53, 0.56];
  return { lit: lerp3(lit, gray, dark * 0.55), shade: lerp3(shade, lerp3(gray, [0, 0, 0], 0.25), dark * 0.7) };
}

const WRAP = `vec3 wrap(vec3 p) { return uCenter + (fract((p - uCenter) / uBox + 0.5) - 0.5) * uBox; }
  float edgeFade(vec3 p) { vec3 q = abs((p - uCenter) / uBox) * 2.0; return 1.0 - smoothstep(0.75, 1.0, max(q.x, max(q.y, q.z))); }`;

export function createWeather(THREE, { scene, camera, controls, renderer, mobile = false, reduced = false }) {
  const mul = mobile ? COUNT.mobile : 1, NR = Math.round(COUNT.rain * mul), NS = Math.round(COUNT.snow * mul);
  const common = () => ({
    uTime: { value: 0 }, uCenter: { value: new THREE.Vector3() }, uBox: { value: new THREE.Vector3(1, 1, 1) },
    uOff: { value: new THREE.Vector3() }, uFall: { value: 1 }, uDrift: { value: new THREE.Vector2() }, uOpacity: { value: 0 }, uColor: { value: new THREE.Color(1, 1, 1) },
  });
  const seeds = (n, k) => { const a = new Float32Array(n * k); for (let i = 0; i < a.length; i++) a[i] = Math.random(); return a; };

  // 비: 빗줄기 하나가 네모 하나(위 끝·아래 끝을 화면에 비춰 일정한 굵기로 편다)
  const rGeo = new THREE.InstancedBufferGeometry();
  rGeo.setAttribute("position", new THREE.Float32BufferAttribute([-1, 0, 0, 1, 0, 0, -1, 1, 0, 1, 1, 0], 3));
  rGeo.setIndex([0, 2, 1, 2, 3, 1]);
  rGeo.setAttribute("aSeed", new THREE.InstancedBufferAttribute(seeds(NR, 4), 4));
  rGeo.instanceCount = 0;
  const rUni = { ...common(), uLen: { value: 1 }, uWidth: { value: 1.3 }, uRes: { value: new THREE.Vector2(1, 1) } };
  const rain = new THREE.Mesh(rGeo, new THREE.ShaderMaterial({
    uniforms: rUni, transparent: true, depthWrite: false, fog: false,
    vertexShader: `attribute vec4 aSeed;
      uniform float uTime, uFall, uLen, uWidth; uniform vec3 uCenter, uBox, uOff; uniform vec2 uDrift, uRes;
      varying float vA;
      ${WRAP}
      void main() {
        float spd = aSeed.w < 0.333 ? 1.0 : aSeed.w < 0.667 ? 1.25 : 1.5;
        vec3 p = wrap((aSeed.xyz + uOff * spd) * uBox);
        vec3 dir = normalize(vec3(uDrift.x, -uFall, uDrift.y));
        vec4 ct = projectionMatrix * viewMatrix * vec4(p, 1.0);
        vec4 cb = projectionMatrix * viewMatrix * vec4(p + dir * uLen * (0.7 + 0.6 * aSeed.w), 1.0);
        vA = edgeFade(p) * mix(1.0, 0.15, position.y);
        if (ct.w < 1.0 || cb.w < 1.0) { vA = 0.0; gl_Position = vec4(0.0, 0.0, 2.0, 1.0); return; }
        vec2 d = (cb.xy / cb.w - ct.xy / ct.w) * uRes; float L = length(d);
        vec2 n = L > 1e-4 ? vec2(-d.y, d.x) / L : vec2(1.0, 0.0);
        vec4 c = position.y < 0.5 ? ct : cb;
        c.xy += n * position.x * uWidth / uRes * c.w;
        gl_Position = c;
      }`,
    fragmentShader: `uniform vec3 uColor; uniform float uOpacity; varying float vA;
      void main() { float a = vA * uOpacity; if (a < 0.004) discard; gl_FragColor = vec4(uColor, a); }`,
  }));
  rain.frustumCulled = false; rain.renderOrder = 4; rain.visible = false; scene.add(rain);

  // 눈: 둥글고 흐린 점. 떨어지면서 좌우로 조금 흔들린다
  const sGeo = new THREE.BufferGeometry();
  sGeo.setAttribute("position", new THREE.BufferAttribute(seeds(NS, 3), 3));
  sGeo.setAttribute("aW", new THREE.BufferAttribute(seeds(NS, 1), 1));
  sGeo.setDrawRange(0, 0);
  const sUni = { ...common(), uSize: { value: 3 }, uRef: { value: 1 }, uDpr: { value: 1 } };
  const snow = new THREE.Points(sGeo, new THREE.ShaderMaterial({
    uniforms: sUni, transparent: true, depthWrite: false, fog: false,
    vertexShader: `attribute float aW;
      uniform float uTime, uFall, uSize, uRef, uDpr; uniform vec3 uCenter, uBox, uOff; uniform vec2 uDrift;
      varying float vA;
      ${WRAP}
      void main() {
        float spd = aW < 0.333 ? 1.0 : aW < 0.667 ? 1.25 : 1.5;
        vec3 q = position + uOff * spd;
        q.xz += vec2(sin(uTime * 1.3 + aW * 40.0), cos(uTime * 1.1 + position.x * 30.0)) * 0.006;
        vec3 p = wrap(q * uBox);
        vec4 mv = viewMatrix * vec4(p, 1.0);
        gl_Position = projectionMatrix * mv;
        gl_PointSize = clamp(uSize * (0.6 + 0.8 * aW) * uRef / max(-mv.z, 1.0), 1.5 * uDpr, 12.0 * uDpr);
        vA = edgeFade(p);
      }`,
    fragmentShader: `uniform vec3 uColor; uniform float uOpacity; varying float vA;
      void main() { float a = smoothstep(0.5, 0.12, length(gl_PointCoord - 0.5)) * vA * uOpacity; if (a < 0.01) discard; gl_FragColor = vec4(uColor, a); }`,
  }));
  snow.frustumCulled = false; snow.renderOrder = 4; snow.visible = false; scene.add(snow);

  // 구름: 카메라를 둘러싼 큰 공 안쪽에 그린다. 지평선 위쪽만 칠하고 지평선 가까이는 옅게 해 하늘색(배경 그라데이션)에 녹인다
  const cUni = { uCover: { value: 0 }, uOff: { value: new THREE.Vector2() }, uLit: { value: new THREE.Color() }, uShade: { value: new THREE.Color() } };
  const cloud = new THREE.Mesh(new THREE.SphereGeometry(100000, 48, 24), new THREE.ShaderMaterial({
    uniforms: cUni, side: THREE.BackSide, transparent: true, depthWrite: false, fog: false,
    vertexShader: `varying vec3 vDir;
      void main() { vDir = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
    fragmentShader: `uniform float uCover; uniform vec2 uOff; uniform vec3 uLit, uShade; varying vec3 vDir;
      float h(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
      float vn(vec2 p) { vec2 i = floor(p), f = fract(p), u = f * f * (3.0 - 2.0 * f);
        return mix(mix(h(i), h(i + vec2(1.0, 0.0)), u.x), mix(h(i + vec2(0.0, 1.0)), h(i + vec2(1.0, 1.0)), u.x), u.y); }
      float fbm(vec2 p) { float s = 0.0, a = 0.5; for (int k = 0; k < 5; k++) { s += a * vn(p); p = p * 2.03 + vec2(17.1, 9.2); a *= 0.5; } return s; }
      void main() {
        vec3 d = normalize(vDir);
        if (d.y <= 0.0 || uCover <= 0.0) discard;
        vec2 uv = d.xz / (d.y + 0.08) * 1.4 + uOff;
        float n = fbm(uv), t = mix(0.74, 0.26, uCover);
        float c = max(smoothstep(t, t + 0.2, n), smoothstep(0.7, 1.0, uCover) * 0.75);
        float a = c * smoothstep(0.0, 0.07, d.y) * (0.55 + 0.4 * uCover);
        if (a < 0.01) discard;
        gl_FragColor = vec4(mix(uLit, uShade, smoothstep(t + 0.08, t + 0.42, n)), a);
      }`,
  }));
  cloud.frustumCulled = false; cloud.renderOrder = -1; cloud.visible = false; scene.add(cloud);

  const state = { pty: null, sky: null, phase: "day", rain: 0, snow: 0 };
  let mix = weatherMix(), time = 0;
  const rOff = new THREE.Vector3(), sOff = new THREE.Vector3();  // 쌓인 떨어진 거리(상자 크기에 대한 비율)
  const v = new THREE.Vector3(), res = new THREE.Vector2();

  function set({ pty = null, sky = null, phase = "day", rain: mmh = 0, snow: cmh = 0 } = {}) {  // rain 시간당 비(mm), snow 시간당 눈(cm)
    Object.assign(state, { pty, sky, phase, rain: mmh, snow: cmh });
    mix = weatherMix(pty, sky, mmh, cmh);
    rGeo.instanceCount = Math.round(NR * mix.rain);
    sGeo.setDrawRange(0, Math.round(NS * mix.snow));
    rain.visible = rGeo.instanceCount > 0; snow.visible = mix.snow > 0; cloud.visible = mix.cover > 0;
    const night = phase === "night";
    rUni.uColor.value.setRGB(...(RAIN_COL[phase] || RAIN_COL.day));
    rUni.uWidth.value = (0.7 + 0.5 * mix.drop) * renderer.getPixelRatio();  // 굵은 빗방울일수록 굵게(보슬비 약 1px, 장대비 약 2px)
    sUni.uColor.value.setRGB(...(night ? [0.78, 0.82, 0.88] : [1, 1, 1]));
    const cc = cloudColors(phase, mix.dark);
    cUni.uLit.value.setRGB(...cc.lit); cUni.uShade.value.setRGB(...cc.shade); cUni.uCover.value = mix.cover;
  }

  function tick(dt, wind = { x: 0, y: 0 }) {
    if (!reduced) time += dt;  // 움직임 줄이기를 켠 기기에서는 내리는 모습을 멈춘 채로 보여 준다
    const t = controls.target, r = camera.position.distanceTo(t);
    cloud.position.copy(camera.position);
    if (!reduced) { cUni.uOff.value.x = (cUni.uOff.value.x + wind.x * dt * 0.004) % 1000; cUni.uOff.value.y = (cUni.uOff.value.y - wind.y * dt * 0.004) % 1000; }
    if (!rain.visible && !snow.visible) return;
    const L = boxLevel(r), fade = 1;
    v.copy(camera.position).lerp(t, 0.4);
    renderer.getDrawingBufferSize(res);
    const box = [L * 1.4, L, L * 1.4], night = state.phase === "night";
    for (const u of [rUni, sUni]) { u.uTime.value = time; u.uCenter.value.copy(v); u.uBox.value.set(...box); }
    const k = L * 0.088;  // 실제 1m/s 를 지도에서 상자 높이의 0.088배/초로 보여 준다(입자 빠르기 배율 평균 1.25 를 곱해 0.11배, 비·눈 같은 배율)
    rUni.uFall.value = k * mix.rainFall; rUni.uLen.value = rUni.uFall.value * 0.11; rUni.uRes.value.copy(res);  // 빠를수록 긴 줄기(눈에 남는 자국)
    rUni.uDrift.value.set(...driftOf(wind.x, wind.y, rUni.uFall.value, mix.rainFall || 1));
    rUni.uOpacity.value = (night ? 0.3 : 0.4) * (0.6 + 0.4 * mix.rain) * fade;
    sUni.uFall.value = k * mix.snowFall; sUni.uRef.value = L * 0.6; sUni.uDpr.value = renderer.getPixelRatio(); sUni.uSize.value = 4.5 * renderer.getPixelRatio();
    sUni.uDrift.value.set(...driftOf(wind.x, wind.y, sUni.uFall.value, mix.snowFall));
    sUni.uOpacity.value = (night ? 0.75 : 0.9) * fade;
    // 떨어진 거리를 상자 크기에 대한 비율로 쌓는다(x·z 는 상자 너비 1.4L, y 는 높이 L 에 대한 비율)
    const acc = (off, u) => {
      if (reduced) return;
      off.x = (off.x + dt * u.uDrift.value.x / box[0]) % OFF_PERIOD; off.y = (off.y - dt * u.uFall.value / box[1]) % OFF_PERIOD; off.z = (off.z + dt * u.uDrift.value.y / box[2]) % OFF_PERIOD;
      u.uOff.value.copy(off);
    };
    acc(rOff, rUni); acc(sOff, sUni);
  }

  return { set, tick, state, meshes: { rain, snow, cloud } };
}

// 알림 설정(screens/alerts.html). resident.js 보다 먼저 불러온다. S, D, HOME, WORD, F, zoneName, esc, toast, $ 는 resident.js 에 있다.
//
// 설정은 바꿀 때마다 서버(/api/me/alerts, alert_settings 표)에 바로 저장해 기기를 바꿔도 남는다(저장 단추 없음).
// 보내기는 서버(backend/alerts.py)가 1시간마다 예보를 보고 한다. 받는 곳:
//  - 기기(켜고 끌 수 있다): 웹은 브라우저 알림(이 기기를 웹 푸시로 등록한다, /sw.js), 앱은 앱 알림. 기기마다 한 번 등록한다.
//  - 더 고를 수 있는 것: 카카오톡. 카카오로 로그인한 계정만. "카카오톡 메시지" 동의를 받아 내 카카오톡(나와의 채팅)으로 보낸다.
// 개인정보 규칙: 장소는 주소가 아니라 동 이름만 고른다. 건강 정보는 묻지 않고 단계로만 고른다.
const AL_TIMES = { always: "하루 종일", day: "평일 낮 08~18시", night: "저녁·밤 18~08시" };  // 예전에 저장한 장소를 보여 줄 때만 쓴다
// 직접 정한 시각: from_h시부터 to_h시 전까지(서버 backend/alerts.py in_window). 끝이 시작보다 작으면 밤을 넘는다
const alHH = h => `${String(h).padStart(2, "0")}시`;
const alTimeText = p => p.time === "custom" ? `${alHH(p.from_h)}~${alHH(p.to_h)}` : AL_TIMES[p.time];
const AL_NAMES = [["어린이집·학교", "school"], ["회사", "work"], ["부모님 댁", "house"]];
const AL_LV = [[1, "거의 없음부터", "1단계 이상 · 아주 자주 와요"], [2, "약함부터", "2단계 이상 · 예민하면"], [3, "보통부터", "3단계 이상 · 자주 알려요"], [4, "짙음부터", "4단계 이상 · 추천"], [5, "매우 짙을 때만", "5단계 · 꼭 필요할 때만"]];
const AL_LEAD = [[30, "30분 전"], [60, "1시간 전"], [120, "2시간 전"]];
const AL_MAX = 4;   // 우리 집 + 3곳
const alDefault = () => ({ on: false, places: [], lv: 4, what: { before: true, clear: true, daily: false, neigh: false }, lead: 60, how: "browser", kakao: false, quiet: false, max: 3 });  // 저장한 적이 없으면 알림이 오지 않으니 꺼짐으로 보인다. 야간 방해 금지는 없앴다. 우리 집은 하루 종일, 추가한 곳은 고른 시간대에 알린다
let AL = null, AL_SAVED = "", AL_LOADING = false, AL_BUSY = false, AL_ERR = false;
const AL_LINK = { push: 0, kakao: false, kakaoUser: false };  // 서버에 등록된 기기 수, 카카오톡 연결 여부, 카카오로 로그인한 계정인지
const alApi = (method, body) => fetch("/api/me/alerts", { method, headers: { Authorization: `Bearer ${S.token}`, ...(body ? { "Content-Type": "application/json" } : {}) },
  body: body ? JSON.stringify(body) : undefined }).then(r => r.ok ? r.json() : Promise.reject(r));
function alLoad() {
  if (AL_LOADING) return; AL_LOADING = true; AL_ERR = false;
  // 이 기기가 이미 웹 푸시에 등록돼 있는지(다른 기기 등록과는 따로 본다)
  if (AL_APP) alAppLoad().catch(() => { }).then(() => AL && renderAlerts());
  else navigator.serviceWorker?.getRegistration("/sw.js").then(r => r && r.pushManager.getSubscription()).then(x => { AL_LINK.here = !!x; }).catch(() => { });
  alKakaoBack().then(() => alApi("GET"))
    .then(j => { const st = j.settings || {}; AL = { ...alDefault(), ...st, kakao: st.kakao ?? st.how === "kakao", how: "browser", quiet: false };  // 예전에는 브라우저와 카카오톡 중 하나만 골랐다(how)
      AL_LINK.push = j.push_devices; AL_LINK.kakao = j.kakao; })
    .catch(() => { AL_ERR = true; })  // 기본값을 보여 주면 저장할 때 원래 설정이 지워진다
    .finally(() => { AL_SAVED = JSON.stringify(AL); AL_LOADING = false; renderAlerts(); });
}
// 카카오 동의 화면에서 돌아오면(?kakao=1) 받은 카카오 토큰을 서버에 넘긴다. 토큰은 화면에 남기지 않는다
async function alKakaoBack() {
  const { data } = await sb.auth.getSession(), ses = data.session;
  AL_LINK.kakaoUser = !!ses && (ses.user.app_metadata.providers || [ses.user.app_metadata.provider]).includes("kakao");
  if (!new URLSearchParams(location.search).has("kakao")) return;
  history.replaceState(null, "", location.pathname);
  if (!ses || !ses.provider_token) return toast("카카오톡을 연결하지 못했어요. 다시 눌러 주세요");
  try { await fetch("/api/me/kakao", { method: "POST", headers: { Authorization: `Bearer ${S.token}`, "Content-Type": "application/json" },
    body: JSON.stringify({ access_token: ses.provider_token, refresh_token: ses.provider_refresh_token || null }) }).then(r => r.ok ? r : Promise.reject());
    toast("카카오톡을 연결했어요"); } catch { toast("카카오톡을 연결하지 못했어요. 다시 눌러 주세요"); }
}
// "카카오톡 메시지" 동의를 받으러 카카오로 갔다가 이 화면으로 돌아온다(같은 카카오 계정이라 로그인은 그대로)
const alKakaoGo = () => sb.auth.signInWithOAuth({ provider: "kakao",
  options: { scopes: "talk_message", redirectTo: `${location.origin}/screens/alerts.html?kakao=1` } });
// 안드로이드 앱(mobile/)은 웹 푸시 대신 앱 알림(Firebase)을 쓴다. SoomgilApp 은 앱이 넣어 준다(MainActivity.java)
const AL_APP = !!window.SoomgilApp && !!window.Capacitor?.isNativePlatform?.();
const AL_NOTI = AL_APP ? "앱 알림" : "브라우저 알림";
const alApp = m => Capacitor.nativePromise("PushNotifications", m, {});
const alAppState = r => r.receive === "granted" || r.receive === "denied" ? r.receive : "default";
async function alAppRegister() {
  const token = await new Promise((res, rej) => {
    const on = (name, fn) => Capacitor.nativeCallback("PushNotifications", "addListener", { eventName: name }, fn);
    on("registration", d => res(d.value)); on("registrationError", rej); setTimeout(rej, 20000);
    alApp("register").catch(rej);
  });
  await fetch("/api/me/push/app", { method: "POST", headers: { Authorization: `Bearer ${S.token}`, "Content-Type": "application/json" },
    body: JSON.stringify({ token }) }).then(r => r.ok ? r : Promise.reject());
  localStorage.setItem("sumgil-app-push", "1"); AL_LINK.here = true;
}
// 알림 설정을 열 때: 허용 상태를 확인하고, 전에 등록한 기기면 다시 등록한다(토큰이 바뀌었을 수 있다)
async function alAppLoad() {
  AL_LINK.noPush = !SoomgilApp.hasPush();  // Firebase 설정 없이 만든 앱: 서버가 보내는 알림은 못 받고, 시연 알림만 띄울 수 있다
  AL_LINK.app = alAppState(await alApp("checkPermissions"));
  if (!AL_LINK.noPush && AL_LINK.app === "granted" && localStorage.getItem("sumgil-app-push")) await alAppRegister();
}
// 이 기기를 알림 받을 곳으로 등록한다(앱 알림·웹 푸시). 허용을 안 하면 등록하지 않는다
async function alPushOn() {
  localStorage.removeItem("sumgil-push-off");
  if (AL_APP) {
    try {
      if (AL_LINK.app === "default") AL_LINK.app = alAppState(await alApp("requestPermissions"));
      if (AL_LINK.app === "granted" && !AL_LINK.noPush) { await alAppRegister(); toast("이 기기에서 알림을 받아요"); }
    } catch { toast("이 기기를 알림 받을 곳으로 등록하지 못했어요"); }
    return renderAlerts();
  }
  if (!("serviceWorker" in navigator) || !("PushManager" in window)) return toast("이 브라우저는 알림을 지원하지 않아요");
  if (alNotiState() === "default") { try { await Notification.requestPermission(); } catch { } }
  if (alNotiState() !== "granted") return renderAlerts();
  try {
    const { key } = await fetch("/api/push/key").then(r => r.ok ? r.json() : Promise.reject());
    const raw = atob(key.replace(/-/g, "+").replace(/_/g, "/")), bytes = Uint8Array.from(raw, c => c.charCodeAt(0));
    const reg = await navigator.serviceWorker.register("/sw.js");
    await navigator.serviceWorker.ready;
    const sub = (await reg.pushManager.getSubscription()) || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes });
    await fetch("/api/me/push", { method: "POST", headers: { Authorization: `Bearer ${S.token}`, "Content-Type": "application/json" },
      body: JSON.stringify(sub.toJSON()) }).then(r => r.ok ? r : Promise.reject());
    AL_LINK.push = Math.max(1, AL_LINK.push); AL_LINK.here = true;
  } catch { toast("이 기기를 알림 받을 곳으로 등록하지 못했어요"); }
  renderAlerts();
}
// 이 기기에서 알림을 받지 않는다. 등록을 풀고(서버에 남은 줄은 다음에 보낼 때 지워진다), 직접 껐다고 적어 두어 저절로 다시 켜지지 않게 한다
const alPushOff = () => localStorage.getItem("sumgil-push-off") === "1";
async function alPushStop() {
  localStorage.setItem("sumgil-push-off", "1"); AL_LINK.here = false;
  await SUMGIL_MENU.forgetDevice(); toast("이 기기에서는 알림을 받지 않아요"); renderAlerts();
}
// 바꾼 설정을 바로 저장한다. 저장하는 사이 또 바꾸면 마지막 모습까지 이어서 저장하고, 못 했으면 저장된 모습으로 되돌린다
async function alSave() {
  if (AL_BUSY) return;
  AL_BUSY = true;
  while (JSON.stringify(AL) !== AL_SAVED) {
    const body = JSON.stringify(AL);
    try { await alApi("PUT", JSON.parse(body)); AL_SAVED = body; }
    catch { AL = JSON.parse(AL_SAVED); toast("바꾼 설정을 저장하지 못했어요. 다시 눌러 주세요"); renderAlerts(); }
  }
  AL_BUSY = false;
}
// 시연 알림: 서버가 우리 동네의 실제 예보로 알림을 바로 한 번 보낸다. 서버 알림이 이 기기에 닿지 않으면 같은 글을 이 기기에 직접 띄운다
async function alLocal(title, body) {
  if (alNotiState() !== "granted") return false;
  if (AL_APP) { if (!SoomgilApp.showAlert) return false; SoomgilApp.showAlert(title, body); return true; }
  const reg = await navigator.serviceWorker.register("/sw.js"); await navigator.serviceWorker.ready;
  await reg.showNotification(title, { body, icon: "/brand/detective-icon.png", badge: "/brand/detective-icon.png", data: { url: "/" } });
  return true;
}
async function alDemo() {
  if (AL_UI.demo) return;
  AL_UI.demo = true; $("alDemo").disabled = true;
  try {
    if (!AL_LINK.here && alNotiState() !== "none" && !alPushOff()) await alPushOn();
    const j = await fetch("/api/me/alerts/test", { method: "POST", headers: { Authorization: `Bearer ${S.token}` } }).then(r => r.ok ? r.json() : Promise.reject());
    const here = (AL_LINK.here && j.sent.includes("push")) || !alPushOff() && await alLocal(j.title, j.text).catch(() => false), kakao = j.sent.includes("kakao");
    const to = [here && "이 기기", kakao && "카카오톡"].filter(Boolean).join("와 ");
    toast(!to ? (alPushOff() ? `${AL_NOTI}이 꺼져 있어요. 켠 뒤 다시 눌러 주세요` : alNotiState() === "denied" ? "알림이 막혀 있어요. 알림을 허용한 뒤 다시 눌러 주세요" : "알림을 띄우지 못했어요. 알림 허용을 확인해 주세요")
      : `${to}에 알림을 보냈어요${AL.kakao && AL_LINK.kakao && !kakao ? ". 카카오톡에는 닿지 않았어요" : ""}`);
  } catch { toast("시연 알림을 보내지 못했어요. 잠시 뒤 다시 눌러 주세요"); }
  AL_UI.demo = false; renderAlerts();
}
// 장소 더하기·고치기 칸(한 줄). edit: 고치는 장소 id(없으면 새로 더하기), name: 장소명(직접 쓴 이름)
const AL_UI = { adding: false, edit: null, name: "", zone: "", from_h: 8, to_h: 18 };
// 알릴 시각은 늘 직접 정한다(time: "custom"). 예전에 고른 시간대는 고칠 때 같은 시각으로 바꿔 보여 준다
const AL_OLD_HOURS = { always: [0, 23], day: [8, 18], night: [18, 8] };
// 시각 고르기: 칸을 누르면 바로 아래에 칸 너비 그대로 00~23시 목록이 뜬다(스크롤). 브라우저 기본 목록 대신 동 목록과 같은 모양
const alHourBtn = (id, label, cur) => `<span class="alsel"><button type="button" class="alpick" id="${id}" aria-label="${label}" aria-haspopup="listbox" aria-expanded="false">${alHH(cur)}</button></span>`;
function alHourPick(btn, get, pick) {
  const box = document.createElement("div");
  box.className = "alhgrid"; box.hidden = true; box.setAttribute("role", "listbox"); btn.parentElement.append(box);
  const draw = () => { box.innerHTML = [...Array(24).keys()].map(h => `<button type="button" role="option" data-h="${h}" class="${h === get() ? "on" : ""}" aria-selected="${h === get()}">${alHH(h)}</button>`).join(""); };
  const close = () => { box.hidden = true; btn.setAttribute("aria-expanded", "false"); };
  btn.onclick = () => { if (!box.hidden) return close(); document.querySelectorAll(".alhgrid").forEach(b => { b.hidden = true; }); draw(); box.hidden = false; btn.setAttribute("aria-expanded", "true"); const on = box.querySelector(".on"); on?.focus({ preventScroll: true }); if (on) box.scrollTop = on.offsetTop - (box.clientHeight - on.offsetHeight) / 2; };
  box.onclick = e => { const b = e.target.closest("[data-h]"); if (!b) return; pick(+b.dataset.h); btn.textContent = alHH(+b.dataset.h); close(); btn.focus(); };
  box.onkeydown = e => { const k = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (e.key === "Escape") { close(); btn.focus(); }
    else if (k) { e.preventDefault(); const h = +(document.activeElement.dataset.h ?? get()); box.querySelector(`[data-h="${(h + k + 24) % 24}"]`).focus(); } };
  box.addEventListener("focusout", e => { if (!box.contains(e.relatedTarget) && e.relatedTarget !== btn) close(); });
}
// 우리 집은 저장하지 않고 늘 맨 앞에 둔다(집이 바뀌면 따라간다)
const alPlaces = () => [{ id: "home", name: "우리 집", icon: "home", zone: HOME.zone, time: "always", on: true, fixed: true }, ...AL.places];

function alNotiState() { return AL_APP ? AL_LINK.app || "none" : !("Notification" in window) ? "none" : Notification.permission; }

// 장소 칸 열기: id 가 있으면 그 장소를 고치고, 없으면 아직 안 쓴 이름으로 새로 시작한다(동은 직접 고른다)
function alOpen(id) {
  const p = AL.places.find(x => x.id === id);
  AL_UI.adding = true; AL_UI.edit = p ? p.id : null;
  if (p) { const [a, b] = p.time === "custom" ? [p.from_h, p.to_h] : AL_OLD_HOURS[p.time]; Object.assign(AL_UI, { name: p.name, zone: p.zone, from_h: a, to_h: b }); }
  else Object.assign(AL_UI, { name: "", zone: "", from_h: 8, to_h: 18 });
}
const alReady = () => !!(AL_UI.name.trim() && AL_UI.zone && AL_UI.from_h !== AL_UI.to_h);
// 장소를 더할 수 있는 동: 서구·북구 하단(서비스 동)
const AL_GRPS = [["27170", "서구"], ["27230", "북구 하단"]];
const alZones = () => AL_GRPS.flatMap(([g, gn]) => D.zones.filter(z => z.id.startsWith(g)).map(z =>
  ({ id: z.id, label: z.name, grp: gn, sub: z.id === HOME.zone ? "우리 집" : "", off: z.id === HOME.zone })));
// 동 칸: 직접 치거나, 칸 바로 아래에 칸 너비 그대로 뜨는 목록에서 고른다(브라우저 기본 목록은 너비가 제각각이라 쓰지 않는다).
// 친 글자가 들어간 것만 보이고, 고른 값 그대로면 전부 보인다. 맞는 동이 없으면 목록을 닫는다. ↑↓로 옮기고 Enter로 고른다
function alCombo(inp, items, pick, enter) {
  const ul = document.createElement("ul");
  ul.className = "alopts"; ul.hidden = true; ul.setAttribute("role", "listbox");
  inp.parentElement.append(ul);
  let list = [], cur = -1;
  const show = () => {
    const q = inp.value.trim(), all = items();
    list = q && !all.some(o => o.label === q) ? all.filter(o => o.label.includes(q)) : all;
    // 구(서구·북구 하단)가 바뀔 때마다 진한 제목 한 줄을 넣는다
    ul.innerHTML = list.map((o, i) => `${o.grp && o.grp !== list[i - 1]?.grp ? `<li class="grp" role="presentation">${esc(o.grp)}</li>` : ""}<li role="option" data-i="${i}" class="${i === cur ? "on" : ""} ${o.off ? "off" : ""}">${esc(o.label)}${o.sub ? `<small>${esc(o.sub)}</small>` : ""}</li>`).join("");
    ul.hidden = !list.length;
    ul.querySelector(".on")?.scrollIntoView({ block: "nearest" });
  };
  const choose = o => { if (!o || o.off) return; inp.value = o.label; ul.hidden = true; pick(o); };
  ul.onmousedown = e => { e.preventDefault(); const li = e.target.closest("li[data-i]"); if (li) choose(list[+li.dataset.i]); };
  inp.onfocus = () => { cur = -1; show(); };
  inp.onblur = () => { ul.hidden = true; };
  inp.addEventListener("input", () => { cur = -1; show(); });
  inp.onkeydown = e => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); if (!list.length) return;
      cur = ul.hidden ? 0 : (cur + (e.key === "ArrowDown" ? 1 : -1) + list.length) % list.length; show(); }
    else if (e.key === "Escape") ul.hidden = true;
    else if (e.key === "Enter") { e.preventDefault(); if (!ul.hidden && cur >= 0) choose(list[cur]); else { ul.hidden = true; enter(); } }
  };
}
// 장소명 · 동 · 알릴 시각을 한 줄에 나란히. 장소명은 직접 쓴다
function alForm() {
  const sel = (id, label, body) => `<label class="alf"><span>${label}</span><span class="alsel">${body}</span></label>`;
  return `<div class="aladd">
    <div class="alfrow">
      ${sel("", "장소 이름", `<input id="alName" maxlength="20" placeholder="예: 회사, 학교" value="${esc(AL_UI.name)}" aria-label="장소 이름" autocomplete="off">`)}
      ${sel("", "동", `<input id="alZone" maxlength="20" placeholder="동 이름을 쓰거나 고르기" value="${AL_UI.zone ? esc(zoneName(AL_UI.zone)) : ""}" aria-label="동" autocomplete="off">`)}
      <div class="alf"><span>알릴 시각</span><span class="alhrs">
        ${alHourBtn("alFrom", "시작 시각", AL_UI.from_h)}<span class="alto">~</span>
        ${alHourBtn("alTo", "끝 시각", AL_UI.to_h)}</span></div>
      <button class="cta alsm alok2" id="alAddOk" ${alReady() ? "" : "disabled"}>${AL_UI.edit ? "고치기" : "추가"}</button>
    </div>
    ${AL_UI.edit ? `<button class="plain alred" id="alAddDel">이 장소 지우기</button>` : ""}</div>`;
}

function renderAlerts() {
  const el = $("al");
  if (!el) return;
  if (!S.logged) {
    el.classList.add("need");
    el.innerHTML = `<div class="card alcard alneed"><h1>알림 설정</h1>
      <p class="muted">${S.checking ? "로그인을 확인하고 있어요…" : "냄새 알림은 로그인해야 쓸 수 있어요."}</p>
      ${S.checking ? "" : `<div class="btnrow"><button class="cta" data-act="login">로그인 · 회원가입</button><button class="sub-btn" data-act="toMap">예보로 가기</button></div>`}</div>`;
    return;
  }
  el.classList.remove("need");
  if (!AL && AL_ERR) {
    el.innerHTML = `<div class="card alcard"><h1>알림 설정</h1><p class="muted">저장한 설정을 불러오지 못했어요.</p><div class="btnrow"><button class="cta" id="alRetry">다시 불러오기</button></div></div>`;
    $("alRetry").onclick = () => { AL_ERR = false; renderAlerts(); };
    return;
  }
  if (!AL) {
    el.innerHTML = `<div class="card alcard"><h1>알림 설정</h1><p class="muted">저장한 설정을 불러오고 있어요…</p></div>`;
    return alLoad();
  }
  const places = alPlaces();
  const noti = alNotiState();
  const seg = (attr, cur, opts, label) => `<div class="alseg" role="group" aria-label="${label}">${opts.map(([v, t]) =>
    `<button class="${cur === v ? "on" : ""}" data-${attr}="${v}" aria-pressed="${cur === v}">${t}</button>`).join("")}</div>`;
  const chk = (key, v, t, s = "") => `<label class="alck"><input type="checkbox" data-ck="${key}" ${v ? "checked" : ""}><span>${t}${s ? `<small>${s}</small>` : ""}</span></label>`;
  // 켜고 끄는 스위치: 어디를 눌러도 지금과 반대로 바뀐다
  const sw = (id, on, label, off = false) => `<button type="button" class="alsw" id="${id}" role="switch" aria-checked="${on}" aria-label="${label}" ${off ? "disabled" : ""}><span>${on ? "켜짐" : "꺼짐"}</span><i></i></button>`;
  const pushOn = AL_LINK.here && noti === "granted";
  const notiLine = alPushOff() ? "켜면 이 기기에서 알림을 받아요" : noti === "granted" ? (AL_LINK.noPush ? `<span class="alwarn">앱 알림 연결을 준비하고 있어요. 지금은 카카오톡으로 받을 수 있어요</span>`
      : AL_LINK.here ? `<span class="alok">이 기기에서 알림을 받아요</span>`
      : `<span class="alwarn">이 기기 등록 필요</span><button class="allink" id="alHere">등록하기</button>`)
    : noti === "default" ? `<span class="alwarn">알림 허용 필요</span><button class="allink" id="alAllow">허용하기</button>`
    : noti === "denied" ? `<span class="alwarn">알림이 막혀 있어요. ${AL_APP ? "휴대폰 설정 → 앱 → 숨길 → 알림" : "주소창 왼쪽 자물쇠"}에서 허용해 주세요</span>`
    : `<span class="alwarn">${AL_APP ? "알림 상태를 확인하지 못했어요" : "이 브라우저는 알림을 지원하지 않아요"}</span>`;
  const kakaoOn = AL.kakao && AL_LINK.kakao;  // 연결까지 돼야 켜진 것이다
  const kakaoLine = AL_LINK.kakao ? `나와의 채팅으로 와요 <button class="allink" id="alKakaoOff">연결 끊기</button>`
    : AL_LINK.kakaoUser ? "켜면 카카오톡 연결 화면으로 가요" : "카카오로 로그인한 계정만 쓸 수 있어요";

  el.innerHTML = `
    <div class="alwrap ${AL.on ? "" : "off"}">
    <section class="card alcard">
      <header class="alhead"><h1>악취 알림</h1>${sw("alOn", AL.on, "악취 알림")}</header>
      <div class="alwide"><h2 class="alt">관심 동네</h2>
          <div class="alpls">${places.map(p => `<span class="alpl ${p.fixed ? "home" : ""} ${p.on ? "" : "dim"} ${AL_UI.adding && AL_UI.edit === p.id ? "editing" : ""}">
            ${p.fixed ? `<button class="alpt alhome" data-home title="우리 집은 하루 종일 알려요">${esc(p.name)} · ${esc(p.zone ? zoneName(p.zone) : HOME.name || "서비스 지역 밖")}</button>`
              : `<button class="alon ${p.on ? "on" : ""}" data-pon="${p.id}" role="switch" aria-checked="${p.on}" aria-label="${esc(p.name)} 알림 ${p.on ? "끄기" : "켜기"}" title="${p.on ? "알림 받는 중 · 눌러서 끄기" : "알림 꺼 둠 · 눌러서 켜기"}"></button><button class="alpt" data-pt="${p.id}" title="눌러서 고치기">${esc(p.name)} · ${esc(zoneName(p.zone))} <small class="alptime">${alTimeText(p)}</small></button><button class="alx" data-del="${p.id}" aria-label="${esc(p.name)} 지우기">✕</button>`}</span>`).join("")}</div>
          ${AL_UI.adding ? alForm() : ""}
          <div class="alpfoot">${!AL_UI.adding && places.length === 1 ? `<span class="alhint">자주 가는 곳을 더하면 함께 알려 드려요</span>` : ""}
          ${AL_UI.adding ? `<button class="aladdl" id="alAddNo">닫기</button>` : places.length < AL_MAX ? `<button class="aladdl" id="alAdd">+ 장소 추가 <small>(${places.length - 1}/${AL_MAX - 1})</small></button>` : ""}</div></div>
    </section>
    <div class="algrid">
      <section class="card alcard"><h2 class="alh">언제 알릴까요</h2>
        <div class="alsec"><h3 class="alt">악취 기준</h3>
        ${seg("lv", AL.lv, AL_LV.map(([v]) => [v, `<u style="background:${F[v]}"></u>${v === 1 ? "거의 없음" : WORD[v]}`]), "악취 기준")}</div>
        <div class="alsec"><h3 class="alt">미리 알림</h3>
        ${seg("lead", AL.lead, AL_LEAD, "미리 알림")}</div>
      </section>
      <section class="card alcard"><h2 class="alh">어떻게 받을까요</h2>
        <div class="alsec"><h3 class="alt">받는 곳</h3>
          <div class="alto2"><div><b>${AL_NOTI}</b><small class="alnoti">${notiLine}</small></div>${sw("alPush", pushOn, AL_NOTI, !pushOn && (noti === "none" || noti === "denied" || AL_LINK.noPush))}</div>
          <div class="alto2"><div><b>카카오톡으로도 받기</b><small class="alnoti">${kakaoLine}</small></div>${sw("alKakao", kakaoOn, "카카오톡으로도 받기", !AL_LINK.kakao && !AL_LINK.kakaoUser)}</div></div>
        <div class="alsec"><h3 class="alt">알림 항목 설정</h3>
        ${chk("w:clear", AL.what.clear, "냄새 빠질 때 (환기)")}
        ${chk("w:daily", AL.what.daily, "저녁 6시에 내일 예보 받기")}
        ${chk("w:neigh", AL.what.neigh, "이웃 제보로 예보가 오를 때")}</div>
        <button type="button" class="aldemo" id="alDemo" ${AL_UI.demo ? "disabled" : ""}>시연 알림 받기</button>
      </section>
    </div>
    </div>`;

  const set = fn => { fn(); renderAlerts(); alSave(); };
  $("alOn").onclick = () => { set(() => { AL.on = !AL.on; }); if (AL.on && !AL_LINK.here && !alPushOff()) alPushOn(); };  // 처음 켤 때 이 기기를 등록한다
  el.querySelectorAll("[data-ck]").forEach(b => b.onchange = () => set(() => {
    const k = b.dataset.ck;
    AL.what[k.slice(2)] = b.checked;
  }));
  el.querySelectorAll("[data-lv]").forEach(b => b.onclick = () => set(() => { AL.lv = +b.dataset.lv; }));
  el.querySelectorAll("[data-lead]").forEach(b => b.onclick = () => set(() => { AL.lead = +b.dataset.lead; }));
  // 장소 칩 앞 체크: 그 장소 알림만 켜고 끈다(지우지 않고 꺼 둔다)
  el.querySelectorAll("[data-pon]").forEach(b => b.onclick = () => set(() => { const p = AL.places.find(x => x.id === b.dataset.pon); if (p) p.on = !p.on; }));
  el.querySelectorAll("[data-del]").forEach(b => b.onclick = () => set(() => { AL.places = AL.places.filter(p => p.id !== b.dataset.del); }));
  if ($("alAdd")) $("alAdd").onclick = () => set(() => alOpen(null));
  // 우리 집 칩: 고칠 것은 없고, 다른 장소를 고치던 칸을 닫고 돌아온다
  el.querySelectorAll("[data-home]").forEach(b => b.onclick = () => set(() => { AL_UI.adding = false; AL_UI.edit = null; }));
  el.querySelectorAll("[data-pt]").forEach(b => b.onclick = () => set(() => alOpen(b.dataset.pt)));
  // 고를 때마다 다시 그리지 않는다(입력 칸이 풀리지 않게). 추가 단추만 켜고 끈다
  const ready = () => { if ($("alAddOk")) $("alAddOk").disabled = !alReady(); };
  const enter = () => { if (alReady()) $("alAddOk").click(); };
  // 장소명은 아무 이름이나 직접 쓴다(고르는 목록 없음)
  if ($("alName")) { $("alName").oninput = e => { AL_UI.name = e.target.value; ready(); };
    $("alName").onkeydown = e => { if (e.key === "Enter") enter(); }; }
  // 동은 이름을 그대로 다 치면 골라진다. 목록에서 골라도 된다
  if ($("alZone")) { $("alZone").oninput = e => { const z = alZones().find(o => o.label === e.target.value.trim() && !o.off); AL_UI.zone = z ? z.id : ""; ready(); };
    alCombo($("alZone"), alZones, o => { AL_UI.zone = o.id; ready(); }, enter); }
  const hrs = () => { ready(); };
  if ($("alFrom")) alHourPick($("alFrom"), () => AL_UI.from_h, h => { AL_UI.from_h = h; hrs(); });
  if ($("alTo")) alHourPick($("alTo"), () => AL_UI.to_h, h => { AL_UI.to_h = h; hrs(); });
  if ($("alAddNo")) $("alAddNo").onclick = () => set(() => { AL_UI.adding = false; });
  if ($("alAddDel")) $("alAddDel").onclick = () => set(() => { AL.places = AL.places.filter(p => p.id !== AL_UI.edit); AL_UI.adding = false; });
  if ($("alAddOk")) $("alAddOk").onclick = () => {
    const name = AL_UI.name.trim().slice(0, 20), preset = AL_NAMES.find(([n]) => n === name);
    if (!alReady()) return;
    if (AL_UI.zone === HOME.zone) return toast("우리 집과 같은 동이에요. 우리 집은 늘 알려 드려요");
    if (AL.places.some(p => p.id !== AL_UI.edit && p.zone === AL_UI.zone && p.time === "custom" && p.from_h === AL_UI.from_h && p.to_h === AL_UI.to_h)) return toast("이미 추가한 동네예요");
    const v = { name, icon: preset ? preset[1] : "pin", zone: AL_UI.zone, time: "custom", from_h: AL_UI.from_h, to_h: AL_UI.to_h };
    set(() => {
      const p = AL.places.find(x => x.id === AL_UI.edit);
      if (p) Object.assign(p, v, { on: true }); else AL.places.push({ id: `p${Date.now()}`, ...v, on: true });
      AL_UI.adding = false;
    });
    toast(AL_UI.edit ? "장소를 고쳤어요" : "장소를 추가했어요");
  };
  $("alPush").onclick = () => pushOn ? alPushStop() : alPushOn();
  if ($("alAllow")) $("alAllow").onclick = alPushOn;
  if ($("alHere")) $("alHere").onclick = alPushOn;
  $("alDemo").onclick = alDemo;
  $("alKakao").onclick = async () => {
    set(() => { AL.kakao = !kakaoOn; });
    if (kakaoOn || AL_LINK.kakao) return;
    while (AL_BUSY) await new Promise(ok => setTimeout(ok, 100));  // 저장이 끝난 뒤 카카오 화면으로 간다
    if (AL.kakao) alKakaoGo();
  };
  if ($("alKakaoOff")) $("alKakaoOff").onclick = async () => {
    try { await fetch("/api/me/kakao", { method: "DELETE", headers: { Authorization: `Bearer ${S.token}` } }).then(r => r.ok ? r : Promise.reject());
      AL_LINK.kakao = false; toast("카카오톡 연결을 끊었어요"); } catch { toast("연결을 끊지 못했어요. 다시 눌러 주세요"); }
    renderAlerts();
  };
}

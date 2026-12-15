// 알림 설정(screens/alerts.html). resident.js 보다 먼저 불러온다. S, D, HOME, WORD, F, zoneName, esc, toast, $ 는 resident.js 에 있다.
//
// 설정은 서버(/api/me/alerts, alert_settings 표)에 저장해 기기를 바꿔도 남는다.
// 보내기는 서버(backend/alerts.py)가 1시간마다 예보를 보고 한다. 받는 방법은 둘 중 하나:
//  - 브라우저 알림: 이 기기를 웹 푸시로 등록한다(/sw.js). 기기마다 한 번 등록한다.
//  - 카카오톡: 카카오로 로그인한 계정만. "카카오톡 메시지" 동의를 받아 내 카카오톡(나와의 채팅)으로 보낸다.
// 개인정보 규칙: 장소는 주소가 아니라 동 이름만 고른다. 건강 정보는 묻지 않고 단계로만 고른다.
const AL_TIMES = { always: "항상", day: "평일 08~18시", night: "저녁·밤 18~08시" };
const AL_NAMES = [["어린이집·학교", "school"], ["회사", "work"], ["부모님 댁", "house"], ["다른 곳", "pin"]];
const AL_LV = [[3, "보통부터", "3단계 이상 · 자주 알려요"], [4, "짙음부터", "4단계 이상 · 추천"], [5, "매우 짙을 때만", "5단계 · 꼭 필요할 때만"]];
const AL_WHAT = [
  ["before", "짙어지기 전에 미리", "고른 단계 이상이 예측되면 미리 알려요. 늘 켜져 있어요"],
  ["clear", "냄새가 풀리면", "다시 옅어지면 \"지금 환기하기 좋아요\"라고 알려요"],
  ["daily", "매일 저녁 6시 내일 예보", "내일 낮까지 가장 짙은 때를 한 번에 알려요"],
  ["neigh", "이웃 제보가 몰리면", "이웃 제보로 예보가 바뀌면 알려요"],
];
const AL_LEAD = [[30, "30분 전"], [60, "1시간 전"], [120, "2시간 전"]];
const AL_MAX = 4;   // 우리 집 + 3곳
const AL_ICON = {
  home: `<path d="M3 11.5 12 4l9 7.5"/><path d="M5.5 10v9.5h13V10"/><path d="M10 19.5v-5h4v5"/>`,
  school: `<path d="M12 4 2.5 9 12 14l9.5-5L12 4z"/><path d="M6.5 11.5V16c1.5 1.6 3.4 2.4 5.5 2.4s4-.8 5.5-2.4v-4.5"/>`,
  work: `<rect x="3.5" y="8" width="17" height="11.5" rx="2"/><path d="M9 8V6a1.5 1.5 0 0 1 1.5-1.5h3A1.5 1.5 0 0 1 15 6v2"/><path d="M3.5 13h17"/>`,
  house: `<path d="M3 11.5 12 4l9 7.5"/><path d="M5.5 10v9.5h13V10"/><path d="M12 16.2c-1.6-1.2-2.4-2.1-2.4-3.1a1.3 1.3 0 0 1 2.4-.7 1.3 1.3 0 0 1 2.4.7c0 1-.8 1.9-2.4 3.1z"/>`,
  pin: `<path d="M12 21s-7-6.2-7-12a7 7 0 0 1 14 0c0 5.8-7 12-7 12z"/><circle cx="12" cy="9" r="2.5"/>`,
};
const alIcon = k => `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${AL_ICON[k] || AL_ICON.pin}</svg>`;

const alDefault = () => ({ on: true, places: [], lv: 4, what: { before: true, clear: true, daily: false, neigh: false }, lead: 60, how: "browser", quiet: true, max: 3 });
let AL = null, AL_SAVED = "", AL_LOADING = false, AL_NEW = false;  // AL_NEW: 서버에 저장한 설정이 아직 없다(보이는 값은 기본값일 뿐 알림이 오지 않는다)
const AL_LINK = { push: 0, kakao: false, kakaoUser: false };  // 서버에 등록된 기기 수, 카카오톡 연결 여부, 카카오로 로그인한 계정인지
const alApi = (method, body) => fetch("/api/me/alerts", { method, headers: { Authorization: `Bearer ${S.token}`, ...(body ? { "Content-Type": "application/json" } : {}) },
  body: body ? JSON.stringify(body) : undefined }).then(r => r.ok ? r.json() : Promise.reject(r));
function alLoad() {
  if (AL_LOADING) return; AL_LOADING = true;
  // 이 기기가 이미 웹 푸시에 등록돼 있는지(다른 기기 등록과는 따로 본다)
  if (AL_APP) alAppLoad().catch(() => { }).then(() => AL && renderAlerts());
  else navigator.serviceWorker?.getRegistration("/sw.js").then(r => r && r.pushManager.getSubscription()).then(x => { AL_LINK.here = !!x; }).catch(() => { });
  alKakaoBack().then(() => alApi("GET"))
    .then(j => { AL = { ...alDefault(), ...(j.settings || {}) }; AL_NEW = !j.settings; AL_LINK.push = j.push_devices; AL_LINK.kakao = j.kakao; })
    .catch(() => { AL = alDefault(); toast("저장한 알림 설정을 불러오지 못했어요"); })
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
  if (!SoomgilApp.hasPush()) { AL_LINK.app = "none"; return; }
  AL_LINK.app = alAppState(await alApp("checkPermissions"));
  if (AL_LINK.app === "granted" && localStorage.getItem("sumgil-app-push")) await alAppRegister();
}
// 이 기기를 알림 받을 곳으로 등록한다(앱 알림·웹 푸시). 허용을 안 하면 등록하지 않는다
async function alPushOn() {
  if (AL_APP) {
    try {
      if (AL_LINK.app === "default") AL_LINK.app = alAppState(await alApp("requestPermissions"));
      if (AL_LINK.app === "granted") { await alAppRegister(); toast("이 기기에서 알림을 받아요"); }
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
const AL_UI = { adding: false, name: 0, zone: null, time: "day", more: false };
// 우리 집은 저장하지 않고 늘 맨 앞에 둔다(집이 바뀌면 따라간다)
const alPlaces = () => [{ id: "home", name: "우리 집", icon: "home", zone: HOME.zone, time: "always", on: true, fixed: true }, ...AL.places];
const alOn = () => alPlaces().filter(p => p.on);

function alNotiState() { return AL_APP ? AL_LINK.app || "none" : !("Notification" in window) ? "none" : Notification.permission; }

// 미리보기 문장(예시). 실제 알림 문구도 이 틀을 따른다
function alMsgs() {
  const z = zoneName((alOn()[0] || alPlaces()[0]).zone), w = WORD[AL.lv], lead = AL_LEAD.find(x => x[0] === AL.lead)[1].replace(" 전", "");
  const m = [];
  m.push(["18:00", `[${z}] ${lead} 뒤 ${AL.lv}단계 ${w}이 예상돼요. 창문을 미리 닫아 두세요.`]);
  if (AL.what.clear) m.push(["21:30", `[${z}] 냄새가 옅어졌어요. 지금 10분 정도 환기하기 좋아요.`]);
  if (AL.what.daily) m.push(["18:00", `[${z}] 내일은 밤 9시~자정에 ${AL.lv}단계 ${w}이 예상돼요.`]);
  if (AL.what.neigh) m.push(["22:10", `[${z}] 이웃 제보로 예보가 ${AL.lv}단계 ${w}으로 올랐어요.`]);
  return m;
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
  if (!AL) {
    el.innerHTML = `<div class="card alcard"><h1>알림 설정</h1><p class="muted">저장한 설정을 불러오고 있어요…</p></div>`;
    return alLoad();
  }
  if (!AL_UI.zone) AL_UI.zone = D.zones.find(z => z.id !== HOME.zone).id;
  const places = alPlaces(), on = alOn(), msgs = alMsgs(), dirty = JSON.stringify(AL) !== AL_SAVED;
  const noti = alNotiState();
  const sw = (key, v, label) => `<button class="alsw ${v ? "on" : ""}" role="switch" aria-checked="${v}" data-sw="${key}" aria-label="${label}"></button>`;
  const q = (n, t, s = "") => `<h2 class="alq"><i>${n}</i>${t}${s ? `<small>${s}</small>` : ""}</h2>`;
  const kakaoLine = AL_LINK.kakao ? `<span class="alok">카카오톡(나와의 채팅)으로 받아요.</span><button class="plain" id="alKakaoOff">연결 끊기</button>`
    : AL_LINK.kakaoUser ? `<span>아직 카카오톡을 연결하지 않았어요.</span><button class="plain" id="alKakao">카카오톡 연결하기</button>`
    : `<span class="alwarn">카카오톡 알림은 카카오로 로그인한 계정에서 쓸 수 있어요.</span>`;
  const notiLine = AL.how === "kakao" ? kakaoLine
    : noti === "granted" ? (AL_LINK.here ? `<span class="alok">이 기기에서 알림을 받아요.</span>`
      : `<span>이 기기를 아직 알림 받을 곳으로 등록하지 않았어요.</span><button class="plain" id="alHere">이 기기 등록</button>`)
    : noti === "default" ? `<span>아직 ${AL_APP ? "앱" : "이 브라우저의"} 알림을 허용하지 않았어요.</span><button class="plain" id="alAllow">허용하기</button>`
    : noti === "denied" ? `<span class="alwarn">알림이 막혀 있어요. ${AL_APP ? "휴대폰 설정 → 앱 → 숨길 → 알림" : "주소창 왼쪽 자물쇠"}에서 허용해 주세요.</span>`
    : `<span class="alwarn">${AL_APP ? "이 앱은 아직 앱 알림을 쓸 수 없어요." : "이 브라우저는 알림을 지원하지 않아요."}</span>`;

  el.innerHTML = `
    <section class="card alcard ${AL.on ? "" : "off"}">
      <header class="alhead">
        <div><h1>악취 알림 설정</h1><p class="muted">우리 동네 냄새가 짙어지기 전에 미리 알려 드려요.</p></div>
        <label class="almaster"><span>${AL_NEW ? "저장 전" : AL.on ? "알림 켜짐" : "알림 꺼짐"}</span>${sw("on", AL.on, "악취 알림 켜기")}</label>
      </header>
      ${AL_NEW ? `<p class="alnew">아직 저장하지 않았어요. 아래에서 고른 뒤 <b>설정 저장</b>을 눌러야 알림이 와요.</p>` : ""}
      <div class="albody">
        ${q(1, "알림 받을 곳", "집 말고도 자주 있는 곳을 더할 수 있어요. 동 이름만 골라요.")}
        <ul class="alplaces">${places.map(p => `<li class="${p.on ? "" : "dim"}"><span class="alpi">${alIcon(p.icon)}</span>
          <span class="alpn"><b>${esc(p.name)}</b><small>${esc(zoneName(p.zone))}${p.fixed ? "" : " · " + AL_TIMES[p.time]}</small></span>
          ${p.fixed ? `<span class="muted">항상 알려요</span>` : `<button class="plain" data-del="${p.id}">지우기</button>${sw("p:" + p.id, p.on, p.name + " 알림")}`}</li>`).join("")}</ul>
        ${AL_UI.adding ? `<div class="aladd">
          <div class="alrow"><span class="lbl">어디인가요</span><div class="alchips">${AL_NAMES.map(([n], i) => `<button class="alchip ${AL_UI.name === i ? "on" : ""}" data-name="${i}">${n}</button>`).join("")}</div></div>
          <div class="alrow"><span class="lbl">어느 동인가요</span><select id="alZone" aria-label="동 고르기">${[["27170", "서구"], ["27230", "북구 하단"]].map(([g, gn]) => `<optgroup label="${gn}">${D.zones.filter(z => z.id.startsWith(g)).map(z => `<option value="${z.id}" ${z.id === AL_UI.zone ? "selected" : ""}>${z.name}</option>`).join("")}</optgroup>`).join("")}</select></div>
          <div class="alrow"><span class="lbl">언제 알릴까요</span><div class="alchips">${Object.entries(AL_TIMES).map(([k, t]) => `<button class="alchip ${AL_UI.time === k ? "on" : ""}" data-time="${k}">${t}</button>`).join("")}</div></div>
          <div class="alrow end"><button class="sub-btn" id="alAddNo">취소</button><button class="cta alsm" id="alAddOk">이 장소 더하기</button></div></div>`
          : places.length < AL_MAX ? `<button class="aladdbtn" id="alAdd">+ 장소 더하기</button>` : `<p class="muted alcap">장소는 우리 집을 넣어 ${AL_MAX}곳까지 둘 수 있어요.</p>`}

        ${q(2, "언제부터 알려 드릴까요?")}
        <div class="alopts">${AL_LV.map(([v, t, s]) => `<button class="alopt ${AL.lv === v ? "on" : ""}" data-lv="${v}" aria-pressed="${AL.lv === v}"><b><u style="background:${F[v]}"></u>${t}</b><small>${s}</small></button>`).join("")}</div>

        ${q(3, "무엇을 알려 드릴까요?")}
        <div class="allines">${AL_WHAT.map(([k, t, s]) => `<div class="alline"><div><b>${t}</b><small>${s}</small>
          ${k === "before" ? `<div class="alchips allead">${AL_LEAD.map(([v, w]) => `<button class="alchip ${AL.lead === v ? "on" : ""}" data-lead="${v}">${w}</button>`).join("")}</div>` : ""}</div>${k === "before" ? `<span class="muted">항상</span>` : sw("w:" + k, AL.what[k], t)}</div>`).join("")}</div>

        ${q(4, "어떻게 받을까요?")}
        <div class="alopts two">
          <button class="alopt ${AL.how === "browser" ? "on" : ""}" data-how="browser" aria-pressed="${AL.how === "browser"}"><b>${AL_NOTI}</b><small>무료 · 등록한 기기에서 받아요</small></button>
          <button class="alopt ${AL.how === "kakao" ? "on" : ""}" data-how="kakao" aria-pressed="${AL.how === "kakao"}"><b>카카오톡</b><small>무료 · 내 카카오톡(나와의 채팅)으로 받아요</small></button>
        </div>
        <p class="alnoti">${notiLine}</p>

        <details class="almore" ${AL_UI.more ? "open" : ""}><summary>조용한 시간과 횟수 <span class="muted">${AL.quiet ? "밤 23:00~07:00 조용히" : "밤에도 알림"} · 하루 ${AL.max ? AL.max + "번까지" : "제한 없음"}</span></summary>
          <div class="alline"><div><b>밤에는 조용히</b><small>23:00~07:00에는 보내지 않아요. 5단계 매우 짙음은 밤에도 알려요.</small></div>${sw("quiet", AL.quiet, "밤에는 조용히")}</div>
          <div class="alline"><div><b>하루 최대 알림</b><small>너무 자주 오지 않게 해요.</small></div><div class="alchips">${[[3, "3번"], [5, "5번"], [0, "제한 없음"]].map(([v, w]) => `<button class="alchip ${AL.max === v ? "on" : ""}" data-max="${v}">${w}</button>`).join("")}</div></div>
        </details>
      </div>
      <footer class="alfoot">
        <span class="muted">${dirty ? "바꾼 내용을 아직 저장하지 않았어요." : "저장된 설정이에요."}</span>
        <button class="sub-btn" id="alTest">시험 알림 보내기</button>
        <button class="cta alsm" id="alSave" ${dirty || AL_NEW ? "" : "disabled"}>설정 저장</button>
      </footer>
    </section>
    <aside class="alside">
      <section class="card alcard">
        <h3>이렇게 와요 <span class="muted">예시</span></h3>
        ${AL.on && msgs.length ? msgs.map(([t, m]) => `<div class="alnote"><small><span>숨길 · 악취 알림</span><span>${t}</span></small>${esc(m)}</div>`).join("")
          : `<p class="muted">${AL.on ? "받을 알림을 켜면 예시가 보여요." : "알림이 꺼져 있어요."}</p>`}
        ${AL.on ? `<p class="alsum"><b>${on.map(p => p.id === "home" ? `우리 집(${zoneName(p.zone)})` : `${p.name}(${zoneName(p.zone)})`).join(", ")}</b>이 <b>${WORD[AL.lv]}(${AL.lv}단계) 이상</b>으로 예상되면 <b>${AL_LEAD.find(x => x[0] === AL.lead)[1]}</b>에 ${AL.how === "kakao" ? "카카오톡" : AL_NOTI}으로 알려 드려요.</p>` : ""}
      </section>
      <p class="muted alcap">숨길이 1시간마다 새 예보를 보고 보내요. 같은 동네의 같은 알림은 3시간 안에 다시 보내지 않아요.</p>
    </aside>`;

  const set = fn => { fn(); renderAlerts(); };
  el.querySelectorAll("[data-sw]").forEach(b => b.onclick = () => set(() => {
    const k = b.dataset.sw;
    if (k === "on" || k === "quiet") AL[k] = !AL[k];
    else if (k.startsWith("w:")) AL.what[k.slice(2)] = !AL.what[k.slice(2)];
    else if (k.startsWith("p:")) { const p = AL.places.find(x => x.id === k.slice(2)); if (p) p.on = !p.on; }
  }));
  el.querySelectorAll("[data-how]").forEach(b => b.onclick = () => set(() => { AL.how = b.dataset.how; }));
  el.querySelectorAll("[data-lv]").forEach(b => b.onclick = () => set(() => { AL.lv = +b.dataset.lv; }));
  el.querySelectorAll("[data-lead]").forEach(b => b.onclick = () => set(() => { AL.lead = +b.dataset.lead; }));
  el.querySelectorAll("[data-max]").forEach(b => b.onclick = () => set(() => { AL.max = +b.dataset.max; AL_UI.more = true; }));
  el.querySelectorAll("[data-del]").forEach(b => b.onclick = () => set(() => { AL.places = AL.places.filter(p => p.id !== b.dataset.del); }));
  el.querySelectorAll("[data-name]").forEach(b => b.onclick = () => set(() => { AL_UI.name = +b.dataset.name; }));
  el.querySelectorAll("[data-time]").forEach(b => b.onclick = () => set(() => { AL_UI.time = b.dataset.time; }));
  const more = el.querySelector(".almore"); more.ontoggle = () => { AL_UI.more = more.open; };
  if ($("alAdd")) $("alAdd").onclick = () => set(() => { AL_UI.adding = true; });
  if ($("alZone")) $("alZone").onchange = e => { AL_UI.zone = e.target.value; };
  if ($("alAddNo")) $("alAddNo").onclick = () => set(() => { AL_UI.adding = false; });
  if ($("alAddOk")) $("alAddOk").onclick = () => set(() => {
    const [name, icon] = AL_NAMES[AL_UI.name];
    AL.places.push({ id: `p${Date.now()}`, name, icon, zone: AL_UI.zone, time: AL_UI.time, on: true });
    AL_UI.adding = false;
  });
  if ($("alAllow")) $("alAllow").onclick = alPushOn;
  if ($("alHere")) $("alHere").onclick = alPushOn;
  if ($("alKakao")) $("alKakao").onclick = alKakaoGo;
  if ($("alKakaoOff")) $("alKakaoOff").onclick = async () => {
    try { await fetch("/api/me/kakao", { method: "DELETE", headers: { Authorization: `Bearer ${S.token}` } }).then(r => r.ok ? r : Promise.reject());
      AL_LINK.kakao = false; toast("카카오톡 연결을 끊었어요"); } catch { toast("연결을 끊지 못했어요. 다시 눌러 주세요"); }
    renderAlerts();
  };
  $("alSave").onclick = async () => {
    try { await alApi("PUT", AL); } catch { return toast("저장하지 못했어요. 다시 눌러 주세요"); }
    AL_SAVED = JSON.stringify(AL); AL_NEW = false;
    toast(AL.on ? "알림 설정을 저장했어요" : "알림을 꺼 두었어요");
    renderAlerts();
    if (AL.on && AL.how === "browser" && !AL_LINK.here) alPushOn();   // 처음 저장할 때 이 기기를 등록한다
    if (AL.on && AL.how === "kakao" && !AL_LINK.kakao && AL_LINK.kakaoUser) alKakaoGo();
  };
  // 시험 알림: 서버가 저장한 방법으로 실제로 한 번 보낸다(예보와 상관없이)
  $("alTest").onclick = async () => {
    if (dirty) return toast("먼저 설정을 저장해 주세요");
    try {
      const r = await fetch("/api/me/alerts/test", { method: "POST", headers: { Authorization: `Bearer ${S.token}` } });
      const j = await r.json().catch(() => ({}));
      toast(r.ok ? (j.how === "kakao" ? "카카오톡으로 시험 알림을 보냈어요" : "시험 알림을 보냈어요") : (j.detail || "보내지 못했어요. 잠시 뒤 다시 해 주세요"));
    } catch { toast("보내지 못했어요. 잠시 뒤 다시 해 주세요"); }
  };

}

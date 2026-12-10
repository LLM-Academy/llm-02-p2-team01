// 알림 설정(screens/alerts.html). resident.js 보다 먼저 불러온다. S, D, HOME, WORD, F, zoneName, esc, toast, $ 는 resident.js 에 있다.
//
// shortcut: 알림을 보내는 서버 기능이 아직 없어서 설정은 이 브라우저(localStorage)에만 남는다.
// "시험 알림 보내기"만 이 브라우저의 알림으로 실제로 뜬다. 서버가 생기면 alLoad·alSave 를 API 호출로 바꾼다.
// 개인정보 규칙: 장소는 주소가 아니라 동 이름만 고른다. 건강 정보는 묻지 않고 단계로만 고른다.
const AL_KEY = "sumgil-alerts";
const AL_TIMES = { always: "항상", day: "평일 08~18시", night: "저녁·밤 18~08시" };
const AL_NAMES = [["어린이집·학교", "school"], ["회사", "work"], ["부모님 댁", "house"], ["다른 곳", "pin"]];
const AL_LV = [[3, "보통부터", "3단계 이상 · 자주 알려요"], [4, "짙음부터", "4단계 이상 · 추천"], [5, "매우 짙을 때만", "5단계 · 꼭 필요할 때만"]];
const AL_WHAT = [
  ["before", "짙어지기 전에 미리", "고른 단계 이상이 예상되면 미리 알려요"],
  ["clear", "냄새가 풀리면", "다시 옅어지면 \"지금 환기하기 좋아요\"라고 알려요"],
  ["daily", "매일 저녁 6시 내일 예보", "내일 가장 짙은 때를 한 번에 알려요"],
  ["neigh", "이웃 제보가 몰리면", "30분 안에 3명 이상 제보해 예보가 바뀌면 알려요"],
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
function alLoad() { try { return { ...alDefault(), ...JSON.parse(localStorage.getItem(AL_KEY) || "{}") }; } catch { return alDefault(); } }
let AL = null, AL_SAVED = "";
const AL_UI = { adding: false, name: 0, zone: null, time: "day", more: false };
// 우리 집은 저장하지 않고 늘 맨 앞에 둔다(집이 바뀌면 따라간다)
const alPlaces = () => [{ id: "home", name: "우리 집", icon: "home", zone: HOME.zone, time: "always", on: true, fixed: true }, ...AL.places];
const alOn = () => alPlaces().filter(p => p.on);

function alNotiState() { return !("Notification" in window) ? "none" : Notification.permission; }
async function alAsk() { if (alNotiState() === "default") { try { await Notification.requestPermission(); } catch { } renderAlerts(); } }

// 미리보기 문장(예시). 실제 알림 문구도 이 틀을 따른다
function alMsgs() {
  const z = zoneName((alOn()[0] || alPlaces()[0]).zone), w = WORD[AL.lv], lead = AL_LEAD.find(x => x[0] === AL.lead)[1].replace(" 전", "");
  const m = [];
  if (AL.what.before) m.push(["18:00", `[${z}] ${lead} 뒤 ${AL.lv}단계 ${w}이 예상돼요. 창문을 미리 닫아 두세요.`]);
  if (AL.what.clear) m.push(["21:30", `[${z}] 냄새가 옅어졌어요. 지금 10분 정도 환기하기 좋아요.`]);
  if (AL.what.daily) m.push(["18:00", `[${z}] 내일은 밤 9시~자정에 ${AL.lv}단계 ${w}이 예상돼요.`]);
  if (AL.what.neigh) m.push(["22:10", `[${z}] 이웃 3명이 제보해 예보가 ${AL.lv}단계 ${w}으로 올랐어요.`]);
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
  if (!AL) { AL = alLoad(); AL_SAVED = JSON.stringify(AL); }
  if (!AL_UI.zone) AL_UI.zone = D.zones.find(z => z.id !== HOME.zone).id;
  const places = alPlaces(), on = alOn(), msgs = alMsgs(), dirty = JSON.stringify(AL) !== AL_SAVED;
  const noti = alNotiState(), anyWhat = Object.values(AL.what).some(Boolean);
  const sw = (key, v, label) => `<button class="alsw ${v ? "on" : ""}" role="switch" aria-checked="${v}" data-sw="${key}" aria-label="${label}"></button>`;
  const q = (n, t, s = "") => `<h2 class="alq"><i>${n}</i>${t}${s ? `<small>${s}</small>` : ""}</h2>`;
  const notiLine = noti === "granted" ? `<span class="alok">이 브라우저에서 알림을 받을 수 있어요.</span>`
    : noti === "default" ? `<span>아직 이 브라우저의 알림을 허용하지 않았어요.</span><button class="plain" id="alAllow">허용하기</button>`
    : noti === "denied" ? `<span class="alwarn">이 브라우저에서 알림이 막혀 있어요. 주소창 왼쪽 자물쇠에서 알림을 허용해 주세요.</span>`
    : `<span class="alwarn">이 브라우저는 알림을 지원하지 않아요.</span>`;

  el.innerHTML = `
    <section class="card alcard ${AL.on ? "" : "off"}">
      <header class="alhead">
        <div><h1>악취 알림 설정</h1><p class="muted">우리 동네 냄새가 짙어지기 전에 미리 알려 드려요.</p></div>
        <label class="almaster"><span>${AL.on ? "알림 켜짐" : "알림 꺼짐"}</span>${sw("on", AL.on, "악취 알림 켜기")}</label>
      </header>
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
          ${k === "before" && AL.what.before ? `<div class="alchips allead">${AL_LEAD.map(([v, w]) => `<button class="alchip ${AL.lead === v ? "on" : ""}" data-lead="${v}">${w}</button>`).join("")}</div>` : ""}</div>${sw("w:" + k, AL.what[k], t)}</div>`).join("")}</div>
        ${anyWhat ? "" : `<p class="alwarn alcap">받을 알림을 하나 이상 켜 주세요.</p>`}

        ${q(4, "어떻게 받을까요?")}
        <div class="alopts two">
          <button class="alopt on" aria-pressed="true"><b>브라우저 알림</b><small>무료 · 이 기기에서 받아요</small></button>
          <button class="alopt" disabled><b>카카오톡 <span class="vtag">준비 중</span></b><small>보내는 방법을 정하면 열려요</small></button>
        </div>
        <p class="alnoti">${notiLine}</p>

        <details class="almore" ${AL_UI.more ? "open" : ""}><summary>조용한 시간과 횟수 <span class="muted">${AL.quiet ? "밤 23:00~07:00 조용히" : "밤에도 알림"} · 하루 ${AL.max ? AL.max + "번까지" : "제한 없음"}</span></summary>
          <div class="alline"><div><b>밤에는 조용히</b><small>23:00~07:00에는 모아 뒀다가 아침에 알려요. 5단계 매우 짙음은 밤에도 알려요.</small></div>${sw("quiet", AL.quiet, "밤에는 조용히")}</div>
          <div class="alline"><div><b>하루 최대 알림</b><small>너무 자주 오지 않게 해요.</small></div><div class="alchips">${[[3, "3번"], [5, "5번"], [0, "제한 없음"]].map(([v, w]) => `<button class="alchip ${AL.max === v ? "on" : ""}" data-max="${v}">${w}</button>`).join("")}</div></div>
        </details>
      </div>
      <footer class="alfoot">
        <span class="muted">${dirty ? "바꾼 내용을 아직 저장하지 않았어요." : "저장된 설정이에요."}</span>
        <button class="sub-btn" id="alTest">시험 알림 보내기</button>
        <button class="cta alsm" id="alSave" ${dirty ? "" : "disabled"}>설정 저장</button>
      </footer>
    </section>
    <aside class="alside">
      <section class="card alcard">
        <h3>이렇게 와요 <span class="muted">예시</span></h3>
        ${AL.on && msgs.length ? msgs.map(([t, m]) => `<div class="alnote"><small><span>숨길 · 악취 알림</span><span>${t}</span></small>${esc(m)}</div>`).join("")
          : `<p class="muted">${AL.on ? "받을 알림을 켜면 예시가 보여요." : "알림이 꺼져 있어요."}</p>`}
        ${AL.on ? `<p class="alsum"><b>${on.map(p => p.id === "home" ? `우리 집(${zoneName(p.zone)})` : `${p.name}(${zoneName(p.zone)})`).join(", ")}</b>이 <b>${WORD[AL.lv]}(${AL.lv}단계) 이상</b>으로 예상되면 ${AL.what.before ? `<b>${AL_LEAD.find(x => x[0] === AL.lead)[1]}</b>에 ` : ""}브라우저 알림으로 알려 드려요.</p>` : ""}
      </section>
      <p class="muted alcap">지금은 설정만 저장돼요. 실제 알림은 서버가 준비되면 보내기 시작해요. <span class="vtag">시안</span></p>
    </aside>`;

  const set = fn => { fn(); renderAlerts(); };
  el.querySelectorAll("[data-sw]").forEach(b => b.onclick = () => set(() => {
    const k = b.dataset.sw;
    if (k === "on" || k === "quiet") AL[k] = !AL[k];
    else if (k.startsWith("w:")) AL.what[k.slice(2)] = !AL.what[k.slice(2)];
    else if (k.startsWith("p:")) { const p = AL.places.find(x => x.id === k.slice(2)); if (p) p.on = !p.on; }
  }));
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
  if ($("alAllow")) $("alAllow").onclick = alAsk;
  $("alSave").onclick = async () => {
    try { localStorage.setItem(AL_KEY, JSON.stringify(AL)); } catch { return toast("저장하지 못했어요. 다시 눌러 주세요"); }
    AL_SAVED = JSON.stringify(AL);
    toast(AL.on ? "알림 설정을 저장했어요" : "알림을 꺼 두었어요");
    renderAlerts();
    if (AL.on) alAsk();   // 처음 저장할 때 브라우저 알림 허용을 묻는다
  };
  $("alTest").onclick = async () => {
    const body = (alMsgs()[0] || ["", `[${zoneName(HOME.zone)}] 시험 알림이에요.`])[1];
    if (alNotiState() === "default") { try { await Notification.requestPermission(); } catch { } }
    if (alNotiState() === "granted") { new Notification("숨길 · 악취 알림 (시험)", { body, icon: "/brand/character.png" }); toast("시험 알림을 보냈어요"); }
    else toast(alNotiState() === "denied" ? "브라우저에서 알림이 막혀 있어요" : "이 브라우저는 알림을 지원하지 않아요");
    renderAlerts();
  };
}

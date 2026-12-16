// 주민 화면(screens/compare.html 동네별 비교, detail.html 동네 상세, report.html 악취 제보)이 같이 쓰는 코드.
// 예보(로그인 전·후 모두)는 3D 지도 첫 화면(/, index.html)이 맡는다.
// 어느 화면인지는 <body data-view="compare|detail|report">로 정한다. 화면을 옮길 때는 주소(?dong=)로 동을 넘긴다.
const D = window.SUMGIL_DATA;
const WORD = ["냄새 거의 없음", "냄새 거의 없음", "약함", "보통", "짙음", "매우 짙음"];
const ACT = ["", "평소처럼 창문을 열고 환기해도 좋아요.", "환기는 괜찮아요. 냄새가 느껴지면 창문을 닫아 주세요.", "천식·비염이 있는 가족은 창문을 닫아 두세요.",
  "창문을 닫고 공기청정기를 켜 두세요. 빨래는 실내에 두세요.", "환기와 바깥 활동을 이 시간 뒤로 미뤄 주세요."];
const F = ["", "var(--l1)", "var(--l2)", "var(--l3)", "var(--l4)", "var(--l5)"];
const T = ["", "var(--t1)", "var(--t2)", "var(--t3)", "var(--t4)", "var(--t5)"];
const DIR = { 0: "북", 45: "북동", 90: "동", 135: "남동", 180: "남", 225: "남서", 270: "서", 315: "북서" };
// 우리 집: 로그인하면 서버(/api/me)에서 받은 동과 약 100m 좌표로 채운다. 로그인 전에는 비어 있다
const NO_HOME = { zone: null, x: null, y: null, addr: "" };
let HOME = NO_HOME;

const S = { view: document.body.dataset.view || "compare", checking: true, grp: null, sort: "now", logged: false, zone: D.meta.defaultZone || D.zones[0].id, idx: 6, family: false, timeline: D.timeline, live: false, ready: false,
  mode: "fc", reports: [], reflected: null, token: null, mine: null, news: 0 };
// 제보 입력 상태
const KINDS = [["탄 내", "천을 태우는 듯한 냄새"], ["화학약품 냄새", "시큼하거나 코를 찌르는 냄새"], ["분뇨·하수 냄새", "하수구, 썩은 달걀 같은 냄새"], ["음식물 냄새", "쉰내, 쓰레기 냄새"], ["기타", "다른 냄새면 직접 적어 주세요"]];
// 냄새 종류 그림(불과 연기 · 독극물 · 똥 · 음식물과 파리). 아래 탭바 그림과 같은 선 굵기로 직접 그렸다. 기타는 그림이 없다
const kIcon = d => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
const KIND_ICON = {
  "탄 내": kIcon('<path d="M12 21.5a5 5 0 0 0 5-5c0-3.3-3.1-4.5-3.8-7.8-2.5 1.5-3.1 3.4-2.9 5-.8-.3-1.3-.9-1.5-1.8A6.2 6.2 0 0 0 7 16.5a5 5 0 0 0 5 5z"/><path d="M5.5 9.5c-1.6-1.5 1.3-2.8 0-4.7M18.5 9.5c-1.6-1.5 1.3-2.8 0-4.7M12 6c-1.3-1.2 1-2.2 0-3.7"/>'),
  "화학약품 냄새": kIcon('<path d="M12 3a7.5 7.5 0 0 0-7.5 7.5c0 2.4 1.2 4.2 3 5.3V19A1.5 1.5 0 0 0 9 20.5h6a1.5 1.5 0 0 0 1.5-1.5v-3.2c1.8-1.1 3-2.9 3-5.3A7.5 7.5 0 0 0 12 3z"/><circle cx="9" cy="11" r="1.7" fill="currentColor"/><circle cx="15" cy="11" r="1.7" fill="currentColor"/><path d="M12 14v1M10.5 18v2.5M13.5 18v2.5"/>'),
  "분뇨·하수 냄새": kIcon('<path d="M6.5 20.5h11a3.2 3.2 0 0 0 1-6.2 3 3 0 0 0-2.4-4.6c.4-2.9-2-3.3-3.7-6.7-.5 2.8-4.4 3-4.5 6.1 0 .3 0 .5.1.7a3 3 0 0 0-2.5 4.5 3.2 3.2 0 0 0 1 6.2z"/><path d="M9.7 13.2v.6M14.3 13.2v.6M9.5 16.5q2.5 1.9 5 0"/>'),
  "음식물 냄새": kIcon('<path d="M9 10.5c-2.9-1.2-6 .7-6 4.3s2.6 6.7 4.6 6.7c.9 0 1.2-.5 2.1-.5s1.2.5 2.1.5c2 0 4.6-3.1 4.6-6.7s-3.1-5.5-6-4.3c-.5.2-.9.2-1.4 0zM9.7 10.5c0-1.7.5-2.9 1.6-3.7"/><circle cx="6.7" cy="15" r=".6" fill="currentColor"/><circle cx="9.5" cy="17.5" r=".6" fill="currentColor"/><path d="M18 4.5v3.5" stroke-width="2.6"/><path d="M17.5 5c-1-2.3-3.7-2.2-3.4-.5.2 1.2 2 1.3 3.4.5zM18.5 5c1-2.3 3.7-2.2 3.4-.5-.2 1.2-2 1.3-3.4.5z"/>'),
};
// 냄새 세기: 지도 예보와 같은 5단계 이름·색을 쓴다. 지도 단계는 계산한 농도이고, 여기 기준은 코로 느낀 정도다.
// 기준 문장은 악취 조사에 쓰는 6단계 악취강도(0~5단계)를 참고해 쉬운 말로 적은 것이다(가정). 한 줄에 들어가게 짧게 둔다
const POWERS = [
  [1, "거의 없음", "신경 써서 맡아야 겨우 느껴져요."],
  [2, "약함", "무슨 냄새인지 겨우 알 정도예요."],
  [3, "보통", "누구나 바로 알아챌 만큼 뚜렷해요."],
  [4, "짙음", "독해서 오래 맡기 힘들어요."],
  [5, "매우 짙음", "숨 쉬기 불편할 만큼 견디기 어려워요."],
];
const WHENS = [[0, "지금"], [10, "10분 전"], [20, "20분 전"]];  // 서버가 30분 안의 악취만 세므로, 세 단추 모두 예보에 반영되는 시각만 둔다
const OTHER_MAX = 30;
const PLACES = [["out", "실외"], ["in", "실내 유입"]];
const MEMO_MAX = 200;
// 서버로 보내는 값: 냄새 종류와 세기(backend/odor_reports.py 의 Report)
const SMELL = { "탄 내": "ironing", "화학약품 냄새": "chemical", "분뇨·하수 냄새": "sewage", "음식물 냄새": "food", "기타": "other" };
// 세기는 지도 예보와 같은 1~5단계를 그대로 보낸다(1 거의 없음은 저장만 하고 예보 반영 인원에는 세지 않는다)
// 동마다 30분 안 제보한 사람 수(서버 /api/reports/count). 1분 동안은 다시 묻지 않는다
const COUNT = {};
function loadCount(zid) {
  const c = COUNT[zid];
  if (!zid || (c && (c.loading || Date.now() - c.at < 60e3))) return;
  COUNT[zid] = { ...c, loading: true };
  fetch(`/api/reports/count?zone=${encodeURIComponent(zid)}`).then(r => r.ok ? r.json() : Promise.reject())
    .then(j => { COUNT[zid] = { people: j.people, at: Date.now() }; render(); })
    .catch(() => { COUNT[zid] = { ...c, loading: false, at: Date.now() }; });
}
let R = null;

const $ = id => document.getElementById(id);
const MOB = matchMedia("(max-width: 720px)");  // 휴대전화 폭(mobile.css 와 같은 기준)
const zoneName = id => (D.zones.find(z => z.id === id) || {}).name || SUMGIL_PROGRESS.OLD_ZONES[id] || "알 수 없는 동";  // 옛 법정동 번호: progress.js
const key = t => `d${t.dir}_s${t.speed.toFixed(1)}_${t.period}_b1_t1`;
// 동 단계는 서버 예보(/api/forecast: 센서 학습 모델·제보 반영이 들어간 1~5단계)를 쓴다. 첫 화면 지도·시간표와 같은 값.
// 서버 예보를 아직 못 받았거나 그 시각이 없으면(지난 기록 다시 보기 등) 미리 계산한 확산 단계로 보여 준다
let SRV = null;  // { 동 번호: { 시(KST): 단계 } }
// 지금 예보를 받는 중("wait")이거나 못 받았으면("none") 비교·상세는 안내만 보여 준다. data.js 의 지난 기록(2026-11-08)을 "지금"으로 그리지 않는다
let srvDone = false, noWind = false;
const noNow = () => noWind ? "none" : S.live && (SRV || srvDone) ? "" : "wait";
const noNowHtml = () => `<div class="card nonow" role="status">${noNow() === "wait" ? `<p>지금 예보를 불러오고 있어요…</p>` : `<b>자료 없음</b><p>지금 예보를 불러오지 못했어요.</p><button class="sub-btn" onclick="location.reload()">다시 불러오기</button>`}</div>`;
const srvLevel = (zid, i) => S.live && SRV && SRV[zid] ? SRV[zid][S.timeline[i].hour] ?? null : null;
const lvl = (zid, i) => { const v = srvLevel(zid, i);
  return v != null ? Math.min(5, Math.max(1, v)) : Math.min(5, Math.max(1, D.zoneLevels[key(S.timeline[i])][zid] ?? 1) + (reflectedAt(zid, i) ? 1 : 0)); };
// 제보 반영: 이 화면에서 방금 낸 제보로 서버가 예보를 올렸으면 지금부터 3칸을 한 단계 올려 보여 준다
function reflectedAt(zid, i) { return !!(S.reflected && S.reflected.zone === zid && i >= S.reflected.from && i < S.reflected.from + 3); }
const people = zid => { loadCount(zid); return (COUNT[zid] && COUNT[zid].people) || 0; };
const clock = m => { const d = new Date(Date.now() - m * 60e3), y = d.toDateString() !== new Date().toDateString(); return `${y ? "어제 " : ""}${d.getHours()}:${String(d.getMinutes()).padStart(2, "0")}`; };
function inRing(x, y, r) { let c = false; for (let i = 0, j = r.length - 1; i < r.length; j = i++) { const [xi, yi] = r[i], [xj, yj] = r[j]; if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c; } return c; }
// 동 하나의 모든 고리: 가장 큰 덩어리의 바깥 선(poly), 구멍(holes), 강·산단에 잘려 떨어진 나머지 덩어리(more). 칠하기와 안팎 판정 모두 짝홀 규칙
const zoneRings = z => [z.poly, ...(z.holes || []), ...(z.more || [])];
const zoneAt = (x, y) => (D.zones.find(z => z.poly && zoneRings(z).filter(r => inRing(x, y, r)).length % 2 === 1) || {}).id || null;
const hourOf = i => S.timeline[i].hour;
const stamp = i => { const t = S.timeline[i]; return t.kind === "obs" ? "지금" : t.label || (t.obs && t.obs.label) || `${t.hour}시`; };
const isHome = () => S.logged && S.zone === HOME.zone;
// 현재 시각 칸: 기상청 바람이 있으면 실측(지금) 칸, 없으면 시험판의 기준 칸(6)
const nowIdx = () => S.live ? Math.max(0, S.timeline.findIndex(t => t.kind === "obs")) : 6;
function ranges(idxs) {
  const out = []; let s = null, p = null;
  idxs.forEach(i => { if (s === null) s = p = i; else if (i === p + 1) p = i; else { out.push([s, p]); s = p = i; } });
  if (s !== null) out.push([s, p]);
  return out;
}
const fmt = ([a, b]) => `${hourOf(a)}시~${(hourOf(b) + 1) % 24}시`;

/* 지도(iframe)와 주고받기 */
// 지도(index.html?embed)에는 이찬영 님 지도와 같은 약속(sumgil-view / sumgil-ready)으로 시각과 동네만 알려 준다
const map = $("map");  // 동네별 비교 화면에는 3D 지도가 없다
function syncMap(focus = false) {
  if (!map || (!S.live && !noWind)) return;  // 지금 바람을 받기 전에는 지도를 지난 기록으로 돌려놓지 않는다(받으면 loadLive 가 알린다)
  const t = S.timeline[S.idx]; let view = "past", idx = S.idx;
  if (S.live) { const hasNow = S.timeline[0].kind === "obs"; view = t.kind === "obs" ? "now" : "next"; idx = t.kind === "obs" ? 0 : S.idx - (hasNow ? 1 : 0); }
  map.contentWindow.postMessage({ type: "sumgil-view", view, idx, zone: S.zone, focus, compact: S.view === "detail" }, location.origin);
}
// 동을 고르면 왼쪽 예보를 그 동으로 바꾸고 지도 카메라도 그 동으로 옮긴다
// 3D 지도를 동네 상세의 오른쪽 칸 위에 겹친다. 다른 페이지에서는 원래 자리로
function placeMap() {
  const w = document.querySelector(".mapwrap"), slot = S.view === "detail" && $("dtMap");
  if (!w) return;
  if (!slot) { w.classList.remove("placed"); w.removeAttribute("style"); return; }
  // 휴대전화는 페이지 전체가 스크롤되므로 문서에 붙여 둔다(화면에 고정하면 지도만 제자리에 남는다)
  const r = slot.getBoundingClientRect(), y = MOB.matches ? scrollY : 0;
  w.classList.add("placed"); Object.assign(w.style, { position: MOB.matches ? "absolute" : "", left: r.left + "px", top: r.top + y + "px", width: r.width + "px", height: r.height + "px" });
}
addEventListener("resize", () => placeMap());
if ($("dt")) $("dt").closest(".left").addEventListener("scroll", placeMap);  // 낮은 화면에서는 이 칸이 스크롤된다: 지도도 제 칸을 따라간다
if ($("dt")) new ResizeObserver(() => placeMap()).observe($("dt"));  // 위 칸 높이가 달라져도 지도 자리를 다시 맞춘다
MOB.addEventListener("change", () => render());
function goZone(id) { S.zone = id; syncMap(true); render(); }
const send = () => syncMap();
addEventListener("message", e => { if (e.origin === location.origin && e.data && e.data.type === "sumgil-ready") { S.ready = true; syncMap(S.view === "detail"); sendFac(); } });
// 끼운 지도에서 전체 보기를 누르면 지도 칸을 화면 가득 키운다(resident.css body.mapfull)
addEventListener("message", e => { if (e.origin === location.origin && e.data && e.data.type === "sumgil-full") document.body.classList.toggle("mapfull", !!e.data.on); });
// 지도가 늦게 준비되면 이미 고른 시설 종류를 다시 알려 준다
function sendFac() { if (map && S.view === "detail" && S.fac) map.contentWindow.postMessage({ type: "sumgil-fac", group: S.fac, zone: S.zone }, location.origin); }
if (map) map.addEventListener("load", () => setTimeout(syncMap, 500));
const KST_HOUR = new Intl.DateTimeFormat("en-US", { timeZone: "Asia/Seoul", hour: "numeric", hourCycle: "h23" });
// 서버 예보가 있는 시간까지만 보여 준다(그 뒤를 확산 표로 채우면 서버와 다른 숫자가 섞인다)
function trimToServer() {
  if (!S.live || !SRV || !S.full) return;
  const hrs = new Set(Object.keys(Object.values(SRV)[0] || {}).map(Number));
  let n = 0; while (n < S.full.length && hrs.has(S.full[n].hour)) n++;
  if (!n) return;
  S.timeline = S.full.slice(0, n); S.idx = Math.min(S.idx, n - 1);
}
async function loadForecast() {
  try {
    const r = await fetch("/api/forecast", { cache: "no-store", signal: AbortSignal.timeout(60000) });
    if (!r.ok) return;
    const d = await r.json();
    SRV = Object.fromEntries((d.zones || []).map(z => [z.zone_id, Object.fromEntries((z.hours || []).map(h => [+KST_HOUR.format(new Date(h.target_at)), h.risk]))]));
    trimToServer();
  } catch { /* 확산 단계 그대로 */ }
  finally { srvDone = true; render(); syncMap(); }
}
// 기상청 바람(wind.json)으로 '지금 + 앞으로' 시간표를 만든다. 못 받으면 비교·상세는 '자료 없음'(noNow)
async function loadLive() {
  try {
    const r = await fetch("/wind.json", { cache: "no-store", signal: AbortSignal.timeout(40000) });
    const d = await r.json();
    if (!d.timeline.length) throw new Error();
    const first = !S.live; S.live = true; S.timeline = S.full = d.timeline;
    if (first) S.idx = 0;
    S.idx = Math.min(S.idx, S.timeline.length - 1);
    trimToServer();
  } catch { noWind = !S.live; }
  render(); syncMap(S.view === "detail");
}

function render() {
  placeMap();
  // 상단
  $("place").innerHTML = `<button class="pick" id="pick" aria-haspopup="dialog" aria-expanded="${!$("pop").hidden}" aria-label="보고 있는 동네 ${zoneName(S.zone)}, 눌러서 바꾸기">
    <svg class="pin" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 21s-7-6.2-7-12a7 7 0 0 1 14 0c0 5.8-7 12-7 12z"/><circle cx="12" cy="9" r="2.5"/></svg>
    ${isHome() ? `우리 집 <small>${HOME.zone ? zoneName(S.zone) : HOME.name || "서비스 지역 밖"}</small>` : zoneName(S.zone)}
    <svg class="chev" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button>`;
  // 오른쪽 위 내 메뉴(usermenu.js): 포인트 칩 + 사람 아이콘 펼침 메뉴. 포인트는 서버 자료(mypage.js MP.pts)가 있을 때만 숫자를 보여 준다
  // 나의 포인트 화면은 자기가 받은 자료(MP.pts)를, 다른 화면은 usermenu.js 가 받아 둔 자료를 쓴다
  const pts = (typeof MP !== "undefined" && MP.pts) || SUMGIL_MENU.pts;
  if (S.logged && S.token) SUMGIL_MENU.load(S.token, render);
  $("nav").innerHTML = S.logged
    ? SUMGIL_MENU.html({ email: S.email || "", place: HOME.zone ? zoneName(HOME.zone) : HOME.name || "", pts: pts ? pts.total : null, streak: pts ? pts.streak : 0, news: S.view !== "mine" && !!S.news, here: S.view === "doc" ? "mine" : S.view })
    : S.noConsent ? `<button class="nav strong" data-act="consent">위치 동의하기</button><button class="nav" data-act="logout">로그아웃</button>`
    : `<button class="nav strong" data-act="login">로그인</button>`;
  if (S.logged) SUMGIL_MENU.bind($("nav"), { logout });

  // 지도 위 안내 (3D 지도가 있는 화면만)
  if ($("note")) {
  $("note").innerHTML = `<div class="scale">거의 없음<span class="ramp">${[1,2,3,4,5].map(v => `<i style="background:${F[v]}"></i>`).join("")}</span>매우 짙음</div>
    <div style="margin-top:4px">${S.live ? "기상청 예보 바람으로 계산한 예측이에요." : `${D.meta.timelineTitle} 실측 바람으로 다시 보기`}</div>`;
  let gh = document.querySelector(".gohome");
  if (S.logged && !gh) { gh = document.createElement("button"); gh.className = "overlay gohome"; gh.dataset.act = "home"; gh.textContent = "우리 집으로 돌아가기"; document.querySelector(".mapwrap").appendChild(gh); }
  if (!S.logged && gh) gh.remove();
  }

  const v = S.view;
  document.body.dataset.view = v;
  $("ptabs").querySelectorAll("a").forEach(a => { a.href = pageHref(a.dataset.view); a.setAttribute("aria-current", a.dataset.view === (v === "detail" ? "compare" : v) ? "page" : "false"); });  // 동네 상세는 동네별 비교 아래 화면이다
  if (v === "compare" || v === "detail") noNow() ? $(v === "compare" ? "cmp" : "dt").innerHTML = noNowHtml() : v === "compare" ? renderCompare() : renderDetail();
  if (v === "history") renderHistory();
  if (v === "mine") renderMine();
  if (v === "doc") renderDoc();
  if (v === "alerts") renderAlerts();
  if (v === "mypage") renderMypage();
  if (v === "report") renderRpMap();
  if (v === "report" && S.mode === "fc") renderNeedLogin();
  bind();
  if (S.mode !== "fc") renderReport();
}

/* ---------- 동네 고르기 ---------- */
function openPop() {
  const pop = $("pop"), cell = id => `<button data-z="${id}" aria-current="${id === S.zone}">${zoneName(id)}</button>`;
  pop.innerHTML = (S.logged ? `<div class="homerow"><button class="homego" data-home>우리 집으로 · ${HOME.addr}</button></div>` : "")
    + GRPS.map(([p, g]) => `<h3>${g}</h3><div class="grid">${D.zones.filter(z => z.id.startsWith(p)).map(z => cell(z.id)).join("")}</div>`).join("");
  pop.style.left = ($("pick").getBoundingClientRect().left) + "px";
  pop.hidden = false; $("pick").setAttribute("aria-expanded", "true");
  pop.querySelectorAll("[data-z]").forEach(b => b.onclick = () => { closePop(); S.grp = null; goZone(b.dataset.z); });
  const h = pop.querySelector("[data-home]"); if (h) h.onclick = () => { closePop(); act("home"); };
  (pop.querySelector('[aria-current="true"]') || pop.querySelector("button")).focus();
}
function closePop(back) { $("pop").hidden = true; const p = $("pick"); if (p) { p.setAttribute("aria-expanded", "false"); if (back) p.focus(); } }
$("pop").addEventListener("click", e => e.stopPropagation());
document.addEventListener("click", () => { if (!$("pop").hidden) closePop(); });
addEventListener("keydown", e => { if (e.key === "Escape" && !$("pop").hidden) closePop(true); });

/* ---------- 동네별 순위 ---------- */
// 서구 9곳, 북구 하단 12곳이라 한 화면에 다 넣으면 줄이 좁아진다. 보고 있는 동이 속한 쪽부터 보여 주고 바꿀 수 있게 한다.
const GRPS = [["27170", "서구"], ["27230", "북구 하단"]];
const ICON_L = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="m15 6-6 6 6 6"/></svg>`;
const ICON_R = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>`;
const grpOf = id => id.startsWith("27230") ? "27230" : "27170";
const grpName = p => GRPS.find(g => g[0] === p)[1];
const at = () => S.idx === nowIdx() ? "지금" : stamp(S.idx);
const hh = i => `${(hourOf(i) + 1) % 24}시`;
const hk = h => h === 0 ? "밤 12시" : h === 12 ? "낮 12시" : `${h}시`;
// 한 동의 계산 결과 묶음(모두 예보 계산값에서 꺼내 쓰고, 새로 수치를 만들지 않는다)
function info(zid) {
  const n = S.timeline.length, i0 = S.idx, ni = nowIdx(), lv = S.timeline.map((_, i) => lvl(zid, i)), l = lv[i0];
  const j3 = Math.min(n - 1, i0 + 3), d3 = lv[j3] - l;
  let strong;
  if (l >= 4) { let e = i0; while (e + 1 < n && lv[e + 1] >= 4) e++; strong = e === n - 1 ? "예보 끝까지" : `${hh(e)}까지`; }
  else { const k = lv.findIndex((v, i) => i > i0 && v >= 4); strong = k < 0 ? "없어요" : `${hourOf(k)}시부터`; }
  let pk = i0; for (let i = i0; i < n; i++) if (lv[i] > lv[pk]) pk = i;
  const clear = l >= 3 ? lv.findIndex((v, i) => i > i0 && v <= 2) : -1;
  const zs = (D.zoneSources[key(S.timeline[i0])] || {})[zid] || [];
  const srcs = zs.map((v, i) => [D.meta.groups[i].label, v]).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]);
  return { lv, l, ni, j3, d3, strong, pk, clear, srcs };
}
const trendText = x => x.d3 > 0 ? `↑ ${x.lv[x.j3]}단계로 짙어져요` : x.d3 < 0 ? `↓ ${x.lv[x.j3]}단계로 옅어져요` : "비슷해요";
// 짙은 순: 기준 시각 단계 → 3시간 뒤 단계 → 이름
function ranked(grp) {
  const j = Math.min(S.timeline.length - 1, S.idx + 3);
  return D.zones.filter(z => z.id.startsWith(grp)).map(z => ({ z, l: lvl(z.id, S.idx), l3: lvl(z.id, j) }))
    .sort((a, b) => b.l - a.l || b.l3 - a.l3 || a.z.name.localeCompare(b.z.name, "ko"));
}
function windLine() {
  const t = S.timeline[S.idx], ws = t.ws ?? (t.obs && t.obs.ws) ?? t.speed;
  return `${DIR[t.dir]}풍 초속 ${ws}m <span class="src">${S.live ? "예보" : "실측"}</span>. 냄새가 ${DIR[(t.dir + 180) % 360]}쪽으로 퍼지는 바람이에요.`;
}
// 시각 고르기: 예보 시간을 한 줄로 늘어놓고 누르면 그 시각으로 바꾼다(넘치면 옆으로 민다). zid 를 주면 그 동의 단계 색 점을 함께 보여 준다
const hourBar = zid => `<div class="hrs" role="group" aria-label="예보 시각 고르기">${S.timeline.map((_, k) => `<button type="button" data-h="${k}" aria-pressed="${k === S.idx}" class="${k === nowIdx() ? "now" : ""}" aria-label="${stamp(k)}${zid ? ` ${lvl(zid, k)}단계` : ""}">${k && !hourOf(k) ? `<small>${k > nowIdx() ? "내일" : "오늘"}</small>` : ""}<b>${k === nowIdx() ? "지금" : `${hourOf(k)}시`}</b>${zid ? `<i style="background:${F[lvl(zid, k)]}"></i>` : ""}</button>`).join("")}</div>`;
let hrsX = 0;  // 다시 그려도 밀어 둔 자리를 지킨다
function bindHours(el) {
  const bar = el.querySelector(".hrs"), on = bar.querySelector('[aria-pressed="true"]');
  bar.scrollLeft = hrsX;
  const l = on.offsetLeft - bar.offsetLeft;
  if (l < bar.scrollLeft || l + on.offsetWidth > bar.scrollLeft + bar.clientWidth) bar.scrollLeft = l - (bar.clientWidth - on.offsetWidth) / 2;
  hrsX = bar.scrollLeft;
  bar.onscroll = () => { hrsX = bar.scrollLeft; };
  bar.querySelectorAll("[data-h]").forEach(b => b.onclick = () => { S.idx = +b.dataset.h; syncMap(); render(); });
}
// 화면 이동: 예보(3D 지도 첫 화면 /) · 동네별 비교(compare.html) · 동네 상세(detail.html) · 지난 예보(history.html) · 악취 제보(report.html) · 제보 내역(myreports.html) · 민원 첨부 자료(report-doc.html) · 알림 설정(alerts.html).
// 보던 동은 ?dong= 으로 넘긴다(동 단위라 집 위치는 담기지 않는다)
const pageHref = (v, zid = S.zone) => v === "compare" ? `/screens/compare.html?dong=${zid}`
  : v === "detail" ? `/screens/detail.html?dong=${zid}`
  : v === "report" ? `/screens/report.html?dong=${zid}`
  : v === "history" ? `/screens/history.html?dong=${zid}`
  : `/?dong=${zid}`;
const gotoView = (v, zid) => { location.href = pageHref(v, zid); };

/* ---------- 작은 평면 지도: 동 경계에 기준 시각 단계 색을 칠한다(계산은 예보 값 그대로) ---------- */
// 냄새를 낼 수 있는 시설: 산단은 경계, 처리 시설은 점. 종류(group)만 있고 이름은 쓰지 않는다
const FAC = [
  ...D.parks.filter(p => p.dye || p.src).map(p => ({ g: p.dye ? "dye" : "industry", poly: p.poly })),
  ...(D.facilities || []).map(f => ({ g: f.group, pt: [f.x, f.y] })),
];
const gLabel = g => (D.meta.groups.find(x => x.id === g) || { label: g }).label;
const FAC_SHORT = { dye: "염색산단", industry: "서대구·제3산단", water: "하수 처리장", food: "음식물 처리장", landfill: "매립장" };
const FAC_NEAR = 4000;  // 동 가운데에서 4km 안
function nearFac(zid) {
  const z = D.zones.find(o => o.id === zid), [cx, cy] = z.labelAt || z.poly[0], by = {};
  FAC.forEach(f => {
    const inside = f.poly && inRing(cx, cy, f.poly);
    let best = Infinity, bp = null;
    (f.poly || [f.pt]).forEach(([x, y]) => { const d = Math.hypot(x - cx, y - cy); if (d < best) { best = d; bp = [x, y]; } });
    if (inside) best = 0;
    if (best <= FAC_NEAR && (!by[f.g] || best < by[f.g].d)) by[f.g] = { g: f.g, d: best, p: bp };
  });
  return Object.values(by).sort((a, b) => a.d - b.d).map(o => {
    const deg = (Math.atan2(o.p[0] - cx, o.p[1] - cy) * 180 / Math.PI + 360) % 360;
    return { ...o, where: o.d < 300 ? "바로 옆" : `${DIR[Math.round(deg / 45) * 45 % 360]}쪽 ${(o.d / 1000).toFixed(1)}km` };
  });
}
function miniMap(grp, sel, bare = false) {
  const zs = D.zones.filter(z => z.poly && z.id.startsWith(grp));
  const pts = zs.flatMap(z => [...z.poly, ...(z.more || []).flat()]), xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys), pad = 60;
  const ring = r => "M" + r.map(([x, y]) => `${x - x0 + pad},${y1 - y + pad}`).join("L") + "Z";  // 북쪽이 위
  const home = S.logged ? HOME.zone : null;
  const order = [...zs].sort((a, b) => (a.id === sel) - (b.id === sel) || (a.id === home) - (b.id === home));  // 강조한 동을 맨 위에
  const lab = z => { const [lx, ly] = z.labelAt || z.poly[0]; return `<text x="${lx - x0 + pad}" y="${y1 - ly + pad}" text-anchor="middle" style="font-size:${(x1 - x0) / 22}px;stroke-width:${(x1 - x0) / 90}px">${z.name}</text>`; };
  return `<svg class="mini" viewBox="0 0 ${x1 - x0 + pad * 2} ${y1 - y0 + pad * 2}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="${grpName(grp)} 동네별 단계 지도">
    ${order.map(z => { const l = lvl(z.id, S.idx);
      return `<path data-mz="${z.id}" class="${z.id === sel ? "sel" : z.id === home ? "home" : ""}" fill-rule="evenodd" d="${zoneRings(z).map(ring).join("")}" style="fill:${F[l]}"><title>${z.name} ${l}단계 ${WORD[l]}</title></path>`; }).join("")}
    ${zs.filter(z => z.id === sel || z.id === home).map(lab).join("")}</svg>${bare ? "" : `
    <div class="legend">거의 없음${[1, 2, 3, 4, 5].map(v => `<i style="background:${F[v]}"></i>`).join("")}매우 짙음<span style="margin-left:auto">예측</span></div>`}`;
}
const legendHtml = () => `<div class="legend">옅음${[1, 2, 3, 4, 5].map(v => `<i style="background:${F[v]}"></i>`).join("")}짙음</div>`;
// 단계 뜻: 범례 옆 글자 단추를 누르면 아래로 다섯 단계와 할 일(ACT)이 펼쳐진다
const lvHelpHtml = () => `<button class="text-btn lvhelp" data-lvhelp aria-expanded="false" aria-controls="lvPop">단계 뜻 보기</button>
  <div class="lvpop" id="lvPop" role="dialog" aria-label="냄새 단계 뜻" hidden><p class="lvh">냄새 단계 뜻</p><p class="lvs">숨길이 계산한 예측 단계예요. 단계마다 할 일을 알려 드려요.</p>
  <ul>${[1, 2, 3, 4, 5].map(v => `<li><i style="background:${F[v]}"></i><b style="color:${T[v]}">${v} ${WORD[v]}</b><span>${ACT[v]}</span></li>`).join("")}</ul></div>`;
function lvHelpSet(on) {
  const b = document.querySelector("[data-lvhelp]"), pop = $("lvPop"); if (!b || !pop) return;
  pop.hidden = !on; b.setAttribute("aria-expanded", on);
}
function bindLvHelp(el) {
  const b = el.querySelector("[data-lvhelp]"), pop = el.querySelector("#lvPop"); if (!b) return;
  b.onclick = e => { e.stopPropagation(); lvHelpSet(pop.hidden); };
  pop.onclick = e => e.stopPropagation();
}
// 바깥을 누르거나 Esc 를 누르면 닫는다(한 번만 건다)
document.addEventListener("click", () => lvHelpSet(false));
document.addEventListener("keydown", e => { if (e.key === "Escape" && $("lvPop") && !$("lvPop").hidden) { lvHelpSet(false); document.querySelector("[data-lvhelp]").focus(); } });
function windCard() {
  const t = S.timeline[S.idx], ws = t.ws ?? (t.obs && t.obs.ws) ?? t.speed, to = (t.dir + 180) % 360;
  return `<div class="card"><h3>${at()} 바람과 퍼지는 방향 <span class="muted">${S.live ? "예보" : "실측"}</span></h3>
    <div class="wind"><svg viewBox="0 0 52 52" aria-hidden="true"><circle cx="26" cy="26" r="24" fill="var(--accent-soft)"/><text x="26" y="10" text-anchor="middle" style="font-size:8px;font-weight:800;fill:var(--sub)">북</text>
      <g transform="rotate(${to} 26 26)"><path d="M26 12 L33 26 H28 V40 H24 V26 H19 Z" fill="var(--accent)"/></g></svg>
      <div><p class="big">${DIR[t.dir]}풍 초속 ${ws}m</p><p class="muted">냄새가 ${DIR[to]}쪽으로 퍼지는 바람이에요.</p></div></div></div>`;
}
function bindMini(el, onPick) { el.querySelectorAll("[data-mz]").forEach(p => p.onclick = () => onPick(p.dataset.mz)); }
const to3d = () => gotoView("home");

/* ---------- 동네별 비교 페이지 ---------- */
// 서구 9곳, 북구 하단 12곳. 한 화면에 들도록 지역을 나눠 보여 준다.
const SORTS = [["now", "지금 짙은 순"], ["peak", "앞으로 짙은 순"], ["name", "이름 순"]];
// 냄새 짙은 시간(4단계 이상): "지금 ~ 7시", "2시 ~ 5시", "9시 넘어서도 계속", "없어요"
function strongText(x) {
  const n = x.lv.length, i0 = S.idx, from = i => i === x.ni ? "지금" : `${hourOf(i)}시`;
  let a = x.l >= 4 ? i0 : x.lv.findIndex((v, i) => i > i0 && v >= 4);
  if (a < 0) return "";
  let e = a; while (e + 1 < n && x.lv[e + 1] >= 4) e++;
  return e === n - 1 ? `${from(a)} ~ ${hourOf(e)}시 넘어서도 계속` : `${from(a)} ~ ${hh(e)}`;
}
const CMP_PAGE = 10;
function renderCompare() {
  const grp = S.grp || grpOf(S.zone), n = S.timeline.length, j3 = Math.min(n - 1, S.idx + 3);
  let rows = D.zones.filter(z => z.id.startsWith(grp)).map(z => ({ z, x: info(z.id) }));
  // 위 "예보 동네 한눈에" 칸은 지역 단추와 상관없이 예보하는 동네 전체(서구·북구 하단)를 센다
  const all = D.zones.map(z => ({ z, l: info(z.id).l })), total = all.length, strong = all.filter(o => o.l >= 4), strongN = strong.length;
  const byLv = [5, 4, 3, 2, 1].map(l => [l, all.filter(o => o.l === l).length]).filter(([, c]) => c);
  const strongWhere = GRPS.map(([p, g]) => [g, strong.filter(o => o.z.id.startsWith(p)).length]).filter(([, c]) => c).map(([g, c]) => `${g} ${c}곳`).join(" · ");
  const homeAny = S.logged && HOME.zone && D.zones.some(z => z.id === HOME.zone);
  const rk = ranked(grp), homeIn = S.logged && grp === grpOf(HOME.zone);
  rows.sort((a, b) => S.sort === "name" ? a.z.name.localeCompare(b.z.name, "ko")
    : S.sort === "peak" ? b.x.lv[b.x.pk] - a.x.lv[a.x.pk] || b.x.l - a.x.l || a.z.name.localeCompare(b.z.name, "ko")
    : rk.findIndex(o => o.z.id === a.z.id) - rk.findIndex(o => o.z.id === b.z.id));
  if (homeIn) rows.sort((a, b) => (b.z.id === HOME.zone) - (a.z.id === HOME.zone));  // 우리 집은 맨 위에
  // 휴대전화에서는 10곳씩 나눠 보여 준다
  const count = rows.length, pages = MOB.matches ? Math.ceil(count / CMP_PAGE) : 1, pg = S.page = Math.min(S.page || 0, pages - 1);
  if (pages > 1) rows = rows.slice(pg * CMP_PAGE, (pg + 1) * CMP_PAGE);
  const t = S.timeline[S.idx], ws = t.ws ?? (t.obs && t.obs.ws) ?? t.speed, to = (t.dir + 180) % 360;
  const tick = i => `${(i + .5) / n * 100}%`;
  // 위: 왼쪽 요약(짙은 동 수 · 단계별 수 · 바람) / 오른쪽 작은 지도. 아래: 거르기 줄 + 동네 표를 한 카드에
  const nGrp = p => D.zones.filter(z => z.id.startsWith(p)).length;
  $("cmp").innerHTML = `
    <div class="cmptop">
      <section class="card cmpsum">
        <div class="cmpsumhd"><span class="muted">예보 동네 한눈에 · ${at()} 예측</span><span class="cmppill">${total}곳 전체</span></div>
        <p class="cmpbig">${strongN ? `${total}곳 중 <em style="color:var(--t5)">${strongN}곳</em>이 냄새 짙어요<small class="where">${strongWhere}</small>` : `${total}곳 모두 짙지 않아요`}</p>
        <div class="cmpchips">${byLv.map(([l, c]) => `<span><i style="background:${F[l]}"></i>${WORD[l].replace("냄새 ", "")} ${c}</span>`).join("")}</div>
        <div class="cmpwind">
          <svg viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="20" r="19" fill="#fff"/><g transform="rotate(${to} 20 20)"><path d="M20 9 L26 20 H22 V31 H18 V20 H14 Z" fill="var(--ink)"/></g></svg>
          <div><span class="muted">${S.live ? "예보 바람" : "현재 바람"}</span><b>${DIR[t.dir]}풍 초속 ${ws}m</b></div>
          <span class="sp"></span><span class="muted cmpwhere">냄새가 ${DIR[to]}쪽으로 퍼지는 바람${ws < 2 ? " · 약해서 오래 머물 수 있어요" : ""}</span>
        </div>
      </section>
      <section class="card cmpmap">
        <div class="cmpmapbox" id="miniBox">${miniMap(grp, S.zone, true)}</div>
        <div class="cmpmapside">
          <h2>${grpName(grp)} ${nGrp(grp)}곳 지도 <span class="vtag">예측</span></h2>
          <p class="muted">동네를 누르면 상세 예보로 바로 이동해요.</p>
          <div class="lgrow">${legendHtml()}${lvHelpHtml()}</div>
          <button class="cmp3d" data-3d><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 2 3 7v10l9 5 9-5V7z"/><path d="m3 7 9 5 9-5M12 12v10"/></svg>3D 지도로 크게 보기</button>
        </div>
      </section>
    </div>
    <section class="card cmpmain">
      <div class="cmpbar">
        <div class="segc" role="group" aria-label="지역">${GRPS.map(([p, g]) => `<button data-grp="${p}" aria-pressed="${p === grp}">${g} ${nGrp(p)}곳</button>`).join("")}</div>
        <div class="segc" role="group" aria-label="정렬">${SORTS.map(([k, tx]) => `<button data-sort="${k}" aria-pressed="${k === S.sort}">${tx}</button>`).join("")}</div>
      </div>
      ${hourBar()}
      <div class="tscroll"><table class="cmp ${rows.length > 9 ? "many" : ""}">
      <thead><tr><th>동네</th><th>${at()} 냄새 <small>예측</small></th><th>3시간 뒤 <small>${hk(hourOf(j3))}</small></th><th>오늘 흐름 <small>${hourOf(0)}시–${hourOf(n - 1)}시</small></th><th>4단계 이상</th><th>추정 방향</th><th></th></tr></thead>
      <tbody>${rows.map(({ z, x }) => { const me = S.logged && z.id === HOME.zone, st = strongText(x);
        const tr = x.d3 > 0 ? ["var(--t5)", `↑ ${x.lv[x.j3]} ${WORD[x.lv[x.j3]]}으로 짙어져요`] : x.d3 < 0 ? ["var(--t1)", `↓ ${x.lv[x.j3]} ${WORD[x.lv[x.j3]]}으로 옅어져요`] : ["var(--sub)", "지금과 비슷해요"];
        return `<tr tabindex="0" data-z="${z.id}" class="${me ? "me" : ""}" aria-label="${z.name} ${x.l}단계 ${WORD[x.l]}, 상세 보기">
        <td class="nm">${z.name}${me ? "<small>우리 집</small>" : ""}</td>
        <td><span class="lvcell"><i style="background:${F[x.l]}"></i>${x.l} ${WORD[x.l]}</span></td>
        <td class="trend" style="color:${tr[0]}">${tr[1]}</td>
        <td>${flowSvg(z.id, x, n)}
          <div class="stripx" style="width:${n * 9 - 2}px" aria-hidden="true"><span style="left:3px;transform:none">${hourOf(0)}시</span>${S.idx > 2 && S.idx < n - 3 ? `<span style="left:${S.idx * 9 + 3}px">${hourOf(S.idx)}시</span>` : ""}<span style="right:0;transform:none">${hourOf(n - 1)}시</span></div></td>
        <td class="when">${st ? `<b>${st}</b>` : `<span class="sub">없어요</span>`}</td>
        <td class="sub">${x.l >= 2 && x.srcs.length ? `${x.srcs[0][0]} 쪽` : "—"}</td>
        <td class="go">${ICON_R}</td></tr>`; }).join("")}</tbody></table>
      </div>
      ${pages > 1 ? `<nav class="cmppg" aria-label="동네 목록 넘기기"><button data-pg="-1" ${pg ? "" : "disabled"}>${ICON_L}이전</button><span class="num">${pg * CMP_PAGE + 1}–${pg * CMP_PAGE + rows.length} / ${count}곳</span><button data-pg="1" ${pg < pages - 1 ? "" : "disabled"}>다음${ICON_R}</button></nav>` : ""}
      <p class="tfoot">줄을 누르면 동네 상세로 이동해요.<span class="srcnote">출처: 대구광역시 서구청 대기정보시스템</span></p></section>`;
  const el = $("cmp"), goDetail = id => gotoView("detail", id);
  bindHours(el); bindLvHelp(el);
  el.querySelectorAll("[data-grp]").forEach(b => b.onclick = () => { S.grp = b.dataset.grp; S.page = 0; render(); });
  el.querySelectorAll("[data-sort]").forEach(b => b.onclick = () => { S.sort = b.dataset.sort; S.page = 0; render(); });
  el.querySelectorAll("[data-pg]").forEach(b => b.onclick = () => { S.page += +b.dataset.pg; render(); document.querySelector(".cmpmain").scrollIntoView({ block: "start" }); });
  el.querySelector("[data-3d]").onclick = to3d;
  // 지도 위 동에 마우스를 올리면 그 동을 검은 테두리와 이름으로 보여 준다. 칸을 벗어나면 지금 동으로 돌아온다
  const box = $("miniBox");
  const showMini = z => {
    if (box.dataset.z === z) return;
    box.dataset.z = z; box.innerHTML = miniMap(grp, z, true); bindMini(box, goDetail);
    box.querySelectorAll("[data-mz]").forEach(p => p.onmouseenter = () => showMini(p.dataset.mz));
  };
  box.dataset.z = ""; showMini(S.zone);
  box.onmouseleave = () => showMini(S.zone);
  el.querySelectorAll("tr[data-z]").forEach(tr => {
    tr.onclick = e => { if (!e.target.closest(".flowbox")) goDetail(tr.dataset.z); };  // 띠를 누르면 시각만 바꾼다(아래)
    tr.onkeydown = e => { if (e.target === tr && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); goDetail(tr.dataset.z); } };
    tr.onmouseenter = tr.onfocus = () => showMini(tr.dataset.z);
  });
  // 오늘 흐름 띠를 누르거나 끌면 기준 시각이 바뀐다. 놓으면 그 시각으로 다시 그린다
  el.querySelectorAll(".flowbox").forEach(fb => fb.onpointerdown = e => {
    e.preventDefault(); e.stopPropagation(); fb.setPointerCapture(e.pointerId);
    const r = fb.getBoundingClientRect(), at = ev => Math.max(0, Math.min(n - 1, Math.floor((ev.clientX - r.left) / r.width * n)));
    let k = at(e);
    fb.onpointermove = ev => { k = at(ev); };
    fb.onpointerup = fb.onpointercancel = () => { fb.onpointermove = fb.onpointerup = fb.onpointercancel = null; if (k !== S.idx) { S.idx = k; syncMap(); render(); } };
  });
  el.querySelector("tbody").onmouseleave = () => showMini(S.zone);
}

/* 동네별 비교 '오늘 흐름': 시간마다 막대 대신 한 줄 띠. 색은 단계 색이 시간 따라 이어지고(그라데이션), 높이도 단계만큼(산 모양).
   지난 시간은 흐리게, 고른 시각은 아래 시각 글자로 보여 준다. 아래 시각 글자(.stripx)와 같은 너비(칸마다 9px) */
function flowSvg(id, x, n) {
  const p = k => ((k + .5) / n * 100).toFixed(2), y = v => 22 - v * 4;
  const d = `M0,22 L0,${y(x.lv[0])} ${x.lv.map((v, k) => `L${p(k)},${y(v)}`).join(" ")} L100,${y(x.lv[n - 1])} L100,22 Z`;
  const past = x.ni > 0 ? `<rect x="0" y="0" width="${x.ni / n * 100}" height="22" fill="#fff" opacity=".6"/>` : "";
  return `<span class="flowbox" style="width:${n * 9 - 2}px"><svg class="flow" viewBox="0 0 100 22" preserveAspectRatio="none" aria-hidden="true">
    <defs><linearGradient id="fg${id}">${x.lv.map((v, k) => `<stop offset="${p(k)}%" style="stop-color:${F[v]}"/>`).join("")}</linearGradient></defs>
    <path d="${d}" fill="url(#fg${id})"/>${past}</svg></span>`;
}
/* ---------- 동네 상세 페이지 ---------- */
function renderDetail() {
  const zid = S.zone, x = info(zid), n = S.timeline.length, me = S.logged && zid === HOME.zone;
  const fut = x.lv.map((v, i) => i >= S.idx ? v : -1);
  const bad = ranges(fut.map((v, i) => v >= 4 ? i : -1).filter(i => i >= 0));
  const upAt = bad.length ? bad[0][0] : -1;  // 고른 시각 뒤 처음 4단계 이상이 되는 때
  const cnt = people(zid), reflected = reflectedAt(zid, nowIdx());
  const t = S.timeline[S.idx], ws = t.ws ?? (t.obs && t.obs.ws) ?? t.speed, to = (t.dir + 180) % 360;
  const nf = nearFac(zid);
  if (S.facZone !== zid) { S.fac = null; S.facZone = zid; }
  // 오늘 이렇게 해요: 고른 시각부터 할 일이 같은 시간끼리 묶은 줄. 기준은 첫 화면 생활 안내(backend/coach.py action_of)와 같다
  // 1·2단계 환기 좋음(한 칸으로 묶는다) · 3단계 짧게 환기 · 4단계 이상 창문 닫기(마스크·외출 미루기)
  const kindOf = v => v >= 4 ? "shut" : v === 3 ? "short" : "good";
  // [할 일, 색]
  const ACT = { good: ["창문 열고 환기하기 좋아요", "good"], short: ["환기는 짧게 해 주세요", "mid"], shut: ["창문 닫고 공기청정기를 켜 주세요", "bad"] };
  const rows = [];
  for (let k = S.idx; k < n; k++) { const c = kindOf(x.lv[k]), g = rows[rows.length - 1];
    if (g && g.c === c) { g.b = k; g.top = Math.max(g.top, x.lv[k]); } else rows.push({ c, s: k, b: k, top: x.lv[k] }); }
  const span = g => g.s === g.b ? hName(g.s) : `${g.s === x.ni ? "지금" : `${hourOf(g.s)}시`} ~ ${hourOf(g.b)}시`;
  const hName = k => k === x.ni ? `지금 ${hourOf(k)}시` : `${hourOf(k)}시`;
  // 아래 칸은 할 일 종류마다 한 칸(닫기 → 짧게 환기 → 환기 괜찮음). 칸 안에 그 할 일을 하는 시간들을 ' · '로 잇는다.
  // 다른 할 일이 있으면 환기 괜찮은 칸은 '그 밖의 시간'으로 쓴다
  const sp = g => g.s === g.b ? hName(g.s) : `${g.s === x.ni ? "지금" : hourOf(g.s)}~${hourOf(g.b)}시`;
  const KIND = { shut: ["창문 닫기", "bad", "공기청정기를 켜고, 외출은 미뤄 주세요"], short: ["짧게 환기", "mid", "창문은 잠깐만 열어 주세요"],
    good: ["환기 괜찮아요", "good", upAt > S.idx ? `빨래는 ${hourOf(upAt)}시 전에 들여 주세요` : ""] };
  const kinds = ["shut", "short", "good"].filter(c => rows.some(g => g.c === c));
  const timesOf = c => c === "good" && kinds.length > 1 ? "그 밖의 시간" : rows.filter(g => g.c === c).map(sp).join(" · ");
  // 냄새가 오는 곳: 4km 안 시설 종류와 지금 냄새 비중(%)을 한 줄에. 비중이 있는데 4km 밖이면 '4km 밖'으로 넣는다
  const share = {};
  x.srcs.forEach(([lb, v]) => { const g = D.meta.groups.find(o => o.label === lb); if (g) share[g.id] = v; });
  const showV = x.l >= 2;
  const fl = [...nf.map(o => ({ g: o.g, where: o.where })),
    ...Object.keys(share).filter(g => !nf.some(o => o.g === g)).map(g => ({ g, where: "4km 밖" }))]
    .map(o => ({ ...o, v: showV ? share[o.g] || 0 : 0 })).sort((a, b) => b.v - a.v).slice(0, 5);
  // 위 요약 한 문장: 지금(고른 시각) 할 일 + 앞으로 짙어지면 미리 할 일
  const head = x.l >= 4 ? "창문을 닫아 주세요. 마스크를 쓰고 외출은 미뤄 주세요."
    : `${x.l === 3 ? "환기는 짧게 해 주세요." : x.l === 2 ? "환기는 괜찮아요." : "창문 열고 환기하기 좋아요."}${upAt > S.idx ? ` ${hourOf(upAt)}시 전에 창문 닫을 준비를 해 주세요.` : ""}`;
  $("dt").innerHTML = `
    <div class="dhead"><div><button class="back" data-back>${ICON_L}동네별 비교</button>
      <h1>${zoneName(zid)}${me ? " (우리 집)" : ""} 냄새 예보</h1></div>
      <button class="cta" data-act="reportHere">악취 제보하기</button></div>
    ${hourBar(zid)}
    <div class="dgrid"><div class="dleft">
      <section class="card dsum">
        <span class="dlv" style="background:${F[x.l]};color:${x.l >= 4 ? "#fff" : "var(--ink)"}">${x.l}</span>
        <div class="dsumt"><small>${at() === "지금" ? `지금 ${hourOf(S.idx)}시 예측` : `${at()} 예측`} · <b style="color:${T[x.l]}">${WORD[x.l]}</b></small><p>${head}</p></div>
        <div class="drank"><small>30분 안 제보</small><b><i class="${cnt ? "on" : ""}" aria-hidden="true"></i>${cnt}명</b>${reflected ? `<small class="on">예보에 반영됐어요</small>` : ""}</div>
      </section>
      <section class="card dgraph">
        <h2>시간대별 예보 <small>점을 누르면 그 시각으로 바뀌어요</small></h2>
        <div class="dchart">
          <div class="dy" aria-hidden="true">${[1, 2, 3, 4, 5].map(l => `<span style="--l:${l - 1};color:${T[l]}">${l}</span>`).join("")}</div>
          <div class="dplot" id="dbars" style="grid-template-columns:repeat(${n},1fr)">
            <div class="dlines" aria-hidden="true">${[0, 1, 2, 3, 4].map(l => `<i style="--l:${l}"></i>`).join("")}</div>
            ${x.lv.map((v, k) => `<button data-i="${k}" class="${k === S.idx ? "cur" : ""} ${k < x.ni ? "past" : ""}" aria-label="${stamp(k)} ${v}단계 ${WORD[v]}"><i style="--l:${v - 1};background:${F[v]}"></i></button>`).join("")}
            <span class="dnow" style="left:${(x.ni + .5) / n * 100}%" aria-hidden="true"><b>현재</b></span>
          </div>
          <span></span>
          <div class="axis dax num" style="grid-template-columns:repeat(${n},1fr)">${S.timeline.map((_, k) => `<span>${k === x.ni ? `<b>${hourOf(k)}시</b>` : (k - x.ni) % 3 === 0 ? hourOf(k) + "시" : ""}</span>`).join("")}</div>
        </div>
        <div class="dline" aria-hidden="true">${S.idx ? `<span style="flex:${S.idx}"></span>` : ""}${rows.map(g => `<i class="${ACT[g.c][1]}" style="flex:${g.b - g.s + 1}" title="${span(g)} ${ACT[g.c][0]}"></i>`).join("")}</div>
      </section>
      <section class="card dtodo">
        <h2>오늘 이렇게 해요</h2>
        <ul class="dacts">${kinds.map(c => `<li class="${KIND[c][1]}"><i class="ddot ${KIND[c][1]}"></i><div><p><b>${KIND[c][0]}</b><b class="dk-t">${timesOf(c)}</b></p>${KIND[c][2] ? `<small>${KIND[c][2]}</small>` : ""}</div></li>`).join("")}</ul>
      </section>
    </div>
    <div class="dright">
      <section class="card mapcol"><h2>냄새가 오는 곳 <small>${hourOf(S.idx)}시, 구역 단위로 추정했어요</small><button class="text-btn" data-3d>3D 지도로 크게 보기</button></h2>
        <div class="dmapbox"><div id="dtMap"></div>
          <p class="dwind"><svg viewBox="0 0 52 52" aria-hidden="true"><g transform="rotate(${to} 26 26)"><path d="M26 8 L35 26 H29 V44 H23 V26 H17 Z" fill="var(--accent)"/></g></svg><b>${DIR[t.dir]}풍 초속 ${ws}m</b> ${S.live ? "예보" : "실측"} · ${DIR[to]}쪽으로 퍼져요</p></div>
        ${fl.length ? `<div class="dflist">${fl.map(o => `<button class="dfrow" data-fac="${o.g}" aria-pressed="${S.fac === o.g}" title="${gLabel(o.g)} 지도에서 보기"><span class="dfpin" aria-hidden="true">${PIN}</span><b>${FAC_SHORT[o.g] || gLabel(o.g)}</b><small>${o.where}</small><i><u style="width:${o.v}%"></u></i><em class="num">${o.v ? `${o.v}%` : "—"}</em></button>`).join("")}</div>
          <p class="fac-h">${showV ? "%는 지금 냄새 비중이에요 · " : ""}시설을 누르면 지도에 보여요</p>`
          : `<p class="muted">4km 안에 냄새를 낼 수 있는 시설이 없어요.</p>`}</section>
    </div></div>
    <p class="dsrc">출처: 대구광역시 서구청 대기정보시스템</p>`;
  const el = $("dt");
  bindHours(el);
  el.querySelector("[data-back]").onclick = () => gotoView("compare");
  el.querySelectorAll("#dbars button").forEach(b => b.onclick = () => { S.idx = +b.dataset.i; syncMap(); render(); });
  el.querySelector("[data-3d]").onclick = to3d;
  // 시설 종류를 누르면 3D 지도에서 그 종류 시설이 깜빡인다(다시 누르면 끔)
  el.querySelectorAll("[data-fac]").forEach(b => b.onclick = () => {
    S.fac = S.fac === b.dataset.fac ? null : b.dataset.fac;
    el.querySelectorAll("[data-fac]").forEach(o => o.setAttribute("aria-pressed", String(o.dataset.fac === S.fac)));
    map.contentWindow.postMessage({ type: "sumgil-fac", group: S.fac, zone: zid }, location.origin);
    if (!S.fac) syncMap(true);
  });
  placeMap();
}

/* ---------- 악취 제보 ---------- */
const OPEN_ST = ["pending", "held", "filtered"];  // 주민이 취소할 수 있는 상태(backend/odor_reports.py OPEN)
const hhmm = t => new Date(t).toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Seoul" });
// 내 제보 가운데 서버가 같은 제보로 보는 것: 같은 동 · 같은 냄새 종류 · 30분 안에 만든 것, 취소 안 한 것
function prevSame() {
  if (!R || !R.zone || !R.kind) return null;
  const code = SMELL[R.kind];
  return (S.mine || []).filter(r => r.zone === R.zone && r.smell === code && r.status !== "canceled" && Date.now() - r.created < 1800e3)
    .sort((a, b) => b.created - a.created)[0] || null;
}
function openReport() {
  R = { where: "home", x: HOME.x, y: HOME.y, zone: HOME.zone, when: 0, kind: null, other: "", level: null, power: null, place: "out", memo: "", picking: false, err: "", out: false };
  S.mode = "rp"; render(); pin3d();
}
// 로그인 전(또는 로그인을 확인하는 동안) 제보 화면
function renderNeedLogin() {
  $("rp").innerHTML = `<div class="sec"><div class="rp-head"><h2>${HORN}악취 제보하기</h2></div>
    <p class="muted" style="margin-top:8px">${S.checking ? "로그인을 확인하고 있어요…" : "악취를 제보하려면 로그인해 주세요. 제보는 제보 내역에도 남아요."}</p>
    ${S.checking ? "" : `<div class="btnrow" style="margin-top:18px"><button class="cta" data-act="login">로그인 · 회원가입</button><button class="sub-btn" data-act="toMap">3D 지도로 가기</button></div>`}</div>`;
}
const segBtns = (list, cur, name, cls = "") => list.map(([v, t, s], i) =>
  `<button type="button" data-${name}="${v}" aria-pressed="${String(v) === String(cur)}" class="${cls && i === list.length - 1 ? cls : ""}">${t}${s ? `<small>${s}</small>` : ""}</button>`).join("");

// 제보 폼 제목 앞 그림(확성기)
const HORN = `<span class="rp-ico" aria-hidden="true"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9.5v5h3.5L13 19V5L7.5 9.5z"/><path d="M16.5 9a4.5 4.5 0 0 1 0 6"/><path d="M19 6.5a8 8 0 0 1 0 11"/></svg></span>`;
const CLOCK = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>`;
// 세기 타일의 표정: 단계 색 동그라미에 입 모양만 달라진다(글을 읽기 전에 먼저 구분되게)
const MOUTH = ["", "M8 14q4 3.6 8 0", "M8.5 15.2h7", "M8.5 16q3.5-2 7 0", "M8 17q4-3.6 8 0", "M7.6 17.4q4.4-5 8.8 0"];
const face = n => `<svg class="rfface" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="11" fill="var(--l${n})"/><g fill="none" stroke="${n < 3 ? "#5b4a12" : "#fff"}" stroke-width="1.8" stroke-linecap="round"><path d="M8.6 9.4v.6M15.4 9.4v.6"/><path d="${MOUTH[n]}"/>${n === 5 ? '<path d="M7 7.4l3 1.2M17 7.4l-3 1.2"/>' : ""}</g></svg>`;
const PIN = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 21s-7-6.2-7-12a7 7 0 0 1 14 0c0 5.8-7 12-7 12z"/><circle cx="12" cy="9" r="2.5"/></svg>`;
const agoText = m => m < 60 ? `${m}분 전` : `${Math.floor(m / 60)}시간${m % 60 ? ` ${m % 60}분` : ""} 전`;
// 지금 쓰던 글(메모, 기타 냄새)은 다시 그려도 남긴다
function keepInputs() {
  const m = $("rpMemo"); if (m) R.memo = m.value;
  const o = $("rpOther"); if (o) R.other = o.value;
}
function renderReport() {
  const el = $("rp");
  renderRpMap();
  if (S.mode === "done") return renderDone();
  keepInputs();
  const focusId = document.activeElement && document.activeElement.id;
  // 같은 동·같은 냄새 종류를 30분 안에 이미 보냈으면 서버는 새로 저장하지 않고 그 제보의 세기만 바꾼다(submit_report).
  // 냄새가 난 시각은 처음 그대로다. 이미 반영됐으면 보내지 못하게 한다
  const prev = prevSame();
  R.redo = prev && OPEN_ST.includes(prev.status) ? prev : null;
  const dup = !!prev && !R.redo;
  const ok = R.zone && !R.out && R.kind && R.power && R.when != null && !R.picking && !dup;
  const whereText = R.err ? `<span class="warn">${R.err}</span>`
    : R.where === "home" ? `<b>${HOME.addr} 근처</b>`
    : R.addr ? `<b>${esc(R.addr)}${R.addr.endsWith("…") ? "" : " 근처"}</b> <span class="muted">(${zoneName(R.zone)})</span>`
    : R.where === "gps" ? `<b>지금 있는 곳</b> <span class="muted">(${zoneName(R.zone)})</span>`
    : `<b>${zoneName(R.zone)}</b> <span class="muted">· 지도에서 고른 곳</span>`;
  const n = people(R.zone || "");
  const stat = !R.zone || R.out ? `<span class="muted">제보 위치를 먼저 골라 주세요.</span>`
    : `<span>${zoneName(R.zone)} 30분 안 제보 <b class="num">${n}명</b></span>
       <span class="${prev ? "warn" : "muted"}">${dup ? "이미 예보에 반영된 제보라 바꿀 수 없어요"
         : R.redo ? `${hhmm(R.redo.created)}에 같은 냄새를 보냈어요 · 보내면 그 제보를 고쳐요`
         : reflectedAt(R.zone, nowIdx()) ? "이미 예보에 반영됐어요" : "30분 안에 같은 동 이웃 3명이 모이면 예보에 반영돼요"}</span>`;
  const pw = POWERS.find(x => x[0] === R.level);
  const picked = !R.err && R.where !== "home" && R.where !== "gps";  // 지도에서 직접 고른 곳
  // '제보하기'를 누르면 확인 창에서 고른 내용을 한 문장으로 다시 보여 준다
  const em = (v, t) => v ? `<em>${v}</em>` : `<em class="no">${t}</em>`;
  const josa = w => { const c = w.charCodeAt(w.length - 1); return c >= 0xac00 && c <= 0xd7a3 && (c - 0xac00) % 28 ? "이" : "가"; };
  const ot = R.other.trim(), kindTxt = R.kind === "기타" ? (!ot ? "기타 냄새" : ot.endsWith("냄새") ? ot : `${ot} 냄새`) : R.kind;
  const sum = !R.zone || R.out ? "" : `${em(R.when == null ? "" : R.when ? agoText(R.when) : "지금", "언제")} ${em(esc(zoneName(R.zone)))} ${R.place === "in" ? "실내로" : "실외에서"} `
    + `${em(kindTxt && esc(kindTxt), "어떤 냄새")}${kindTxt ? josa(kindTxt) : "가"} ${em(pw && `${pw[0]}단계 ${pw[1]}`, "얼마나")}${pw ? "으로" : ""} ${R.place === "in" ? "들어왔어요" : "났어요"}.`;
  el.innerHTML = `
    <div class="rp-head"><h2>${HORN}악취 제보하기</h2></div>
    <div class="rfrow">
      <span class="rflb">제보 위치</span>
      <div><div class="rfwhere"><p class="where">${PIN}<span class="wtext"><span>${whereText}</span></span></p>
          <div class="chips">${[["home", "우리 집"], ["gps", "현재 위치"]].map(([v, t]) => `<button type="button" data-w="${v}" aria-pressed="${R.where === v}">${t}</button>`).join("")}</div></div>
        <p class="rfnote${picked ? " warn" : " rp-hint"}">${picked ? "냄새를 직접 느낀 곳만 골라 주세요. 지금 있는 곳이면 '현재 위치'를 눌러 주세요."
          : "지도를 눌러 다른 곳으로 바꿀 수 있어요. 위치는 동과 약 100m 단위로만 저장하고, 예보에 반영되면 지도에 그 부근을 표시해요."}</p></div>
    </div>
    <div class="rfrow">
      <span class="rflb">발생 시각</span>
      <div><div class="rffill">${segBtns(WHENS, R.when, "t")}</div>
        <p class="rfwhen">${CLOCK}30분 안의 악취만 예보에 반영해요</p></div>
    </div>
    <div class="rfrow">
      <span class="rflb">냄새 종류</span>
      <div><div class="rffill kinds">${KINDS.map(([t, s]) => `<button type="button" data-k="${t}" title="${s || ""}" aria-label="${t}" aria-pressed="${t === R.kind}">${KIND_ICON[t] || ""}<span>${t.replace(/ 냄새$/, "")}</span></button>`).join("")}</div>
        ${R.kind === "기타" ? `<input id="rpOther" class="rfother" maxlength="${OTHER_MAX}" placeholder="어떤 냄새인지 적어 주세요 (선택, 예: 고무 타는 냄새)" aria-label="기타 냄새">` : ""}</div>
    </div>
    <div class="rfrow big">
      <span class="rflb">냄새 세기</span>
      <div class="rfpw"><div class="rftiles">${POWERS.map(([n, t, d]) => `<button type="button" data-p="${n}" title="${d}" aria-pressed="${n === R.level}"><i style="background:var(--l${n})"></i>${face(n)}<small>${n}단계</small><b>${t}</b></button>`).join("")}</div>
        <div class="rfsay"><span class="rfsayt" aria-live="polite">${pw ? `<b class="l${pw[0]}" style="background:var(--l${pw[0]})">${pw[0]}단계</b><span>${pw[2]}</span>` : `<span class="muted">냄새가 얼마나 강했는지 하나를 골라 주세요.</span>`}</span>
          <button type="button" class="pwmore" data-r="pwall" aria-expanded="${!!R.pwOpen}">${R.pwOpen ? "기준 접기" : "기준 한눈에 보기"}</button>
        ${R.pwOpen ? `<ul class="pwall">${POWERS.map(([n, t, d]) => `<li><i style="background:var(--l${n})"></i><span>${n}단계</span><b>${t}</b><span>${d}</span></li>`).join("")}</ul>` : ""}</div></div>
    </div>
    <div class="rfrow">
      <span class="rflb">느낀 곳 · 메모</span>
      <div class="rfline"><div class="rffill place">${segBtns(PLACES, R.place, "pl")}</div>
        <textarea id="rpMemo" class="rfmemo" rows="1" maxlength="${MEMO_MAX}" aria-label="메모(선택). 나와 숨길 관리자만 봐요" placeholder="메모(선택)"></textarea></div>
    </div>
    <div class="sec last rffoot">
      <div class="rfbar"><div class="rpstat">${stat}</div>
        <button class="cta" data-r="submit" ${ok ? "" : "disabled"}>${R.redo ? "고쳐서 보내기" : "제보하기"}</button></div>
    </div>`;
  $("rpMemo").value = R.memo;
  growMemo(); $("rpMemo").oninput = growMemo; runWhere();
  if ($("rpOther")) $("rpOther").value = R.other;
  el.querySelectorAll("[data-w]").forEach(b => b.onclick = () => setWhere(b.dataset.w));
  el.querySelectorAll("[data-t]").forEach(b => b.onclick = () => { R.when = +b.dataset.t; renderReport(); });
  el.querySelectorAll("[data-k]").forEach(b => b.onclick = () => { R.kind = b.dataset.k; renderReport(); if (R.kind === "기타") $("rpOther").focus(); });
  el.querySelectorAll("[data-p]").forEach(b => b.onclick = () => { R.level = +b.dataset.p; R.power = POWERS[R.level - 1][1]; renderReport(); });
  el.querySelectorAll("[data-pl]").forEach(b => b.onclick = () => { R.place = b.dataset.pl; renderReport(); });
  el.querySelector("[data-r=pwall]").onclick = () => { R.pwOpen = !R.pwOpen; renderReport(); };
  el.querySelector("[data-r=submit]").onclick = async () => { if (ok && await rpAsk(sum, R.redo)) submitReport(); };
  if (focusId && $(focusId) && focusId !== "rpMemo") $(focusId).focus();  // 다시 그린 뒤에도 쓰던 칸에 머문다
}
// 메모가 길어지면 칸이 아래로 늘어난다
function growMemo() { const m = $("rpMemo"); if (m) { m.style.height = "auto"; m.style.height = m.scrollHeight + 2 + "px"; } }
// 제보 위치 글이 칸보다 길면 음악 제목처럼 왼쪽으로 천천히 밀어 끝까지 보여 준다(움직임은 resident.css .wtext.run)
function runWhere() {
  const box = document.querySelector("#rp .wtext"); if (!box) return;
  const over = box.firstElementChild.scrollWidth - box.clientWidth;
  box.classList.toggle("run", over > 2);
  box.style.setProperty("--over", `${-over}px`); box.style.setProperty("--sec", `${4 + over / 25}s`);
}
addEventListener("resize", runWhere);
// 예보하는 동 밖을 골랐을 때: 킁이가 화면 가운데에 크게 나와 알려 주고 잠시 뒤 사라진다(누르면 바로 닫힌다)
function outPop() {
  document.querySelector(".outpop")?.remove();
  const d = document.createElement("div"); d.className = "outpop"; d.setAttribute("role", "alert");
  d.innerHTML = `<img src="/brand/mascot/detective-smell.png" alt=""><b>킁이가 아직 서구 밖은<br>조사해 보지 못했어요</b><span>서구·북구 하단 안에서 골라 주세요.</span>`;
  d.onclick = () => d.remove();
  document.body.appendChild(d); setTimeout(() => d.remove(), 3500);
}
// 기준 한눈에 보기 창은 겹쳐 뜨는 창이라 바깥을 누르거나 Esc 를 누르면 닫는다(듣는 곳은 한 번만 단다)
const pwShut = e => {
  if (!R || !R.pwOpen || S.mode !== "rp") return;
  if (e.type === "keydown" ? e.key === "Escape" : !e.target.closest(".pwall, [data-r=pwall]")) { R.pwOpen = false; renderReport(); }
};
document.addEventListener("pointerdown", pwShut, true); document.addEventListener("keydown", pwShut);
// 보내기 전 확인 창: 탐정 캐릭터가 고른 내용을 한 문장으로 되묻는다. "제보하기"를 눌러야 보내고, Esc 나 "다시 고르기"는 보내지 않는다
function rpAsk(sum, redo) {
  keepInputs();
  const d = document.createElement("dialog");
  // 제보 확인 창: 제보 취소 확인 창(mine.js myAsk)과 같은 모양. 가운데 캐릭터 · 제목 · 받아 적은 문장 · 같은 폭 두 단추
  d.className = "myask askc rpask"; d.setAttribute("aria-labelledby", "rpAskT");
  d.innerHTML = `<form method="dialog"><img class="rpask-char" src="/brand/mascot/detective-intro.png" alt="" width="458" height="430">
      <h3 id="rpAskT">${redo ? "이 내용으로 고칠까요?" : "이대로 제보할까요?"}</h3>
      <p class="rpask-sum">${sum}</p>${redo ? `<p class="rpask-redo">${hhmm(redo.created)}에 보낸 같은 냄새 제보(${redo.level}단계)를 고쳐요.<br>냄새가 난 시각은 처음 그대로예요.</p>` : ""}
    <div class="askc-btns"><button class="askc-no" value="no">다시 고르기</button><button class="askc-yes rpask-go" value="yes" autofocus>${redo ? "고쳐서 보내기" : "제보하기"}</button></div></form>`;
  document.body.appendChild(d); d.showModal();
  return new Promise(ok => { d.onclose = () => { d.remove(); ok(d.returnValue === "yes"); }; });
}
/* ---------- 제보 위치: 왼쪽 3D 지도(index.html?embed&pick)에서 찍는다 ----------
   지도를 누르면 3D 지도가 {type:"sumgil-picked", x, y}(지도 m)를 보내고, 이 화면이 동을 정한다.
   "우리 집"·"현재 위치"를 고르면 {type:"sumgil-pin"}으로 3D 지도의 핀을 옮긴다.
   찍은 곳의 주소는 카카오 주소 찾기로 화면에만 보여 주고, 서버에는 동과 약 100m로 줄인 좌표만 보낸다. */
const G = D.meta.geo;
const toLocal = (lat, lon) => { const dl = lon - G.lon0, dp = lat - G.lat0; return [G.ax * dl + G.bx * dp, G.ay * dl + G.by * dp]; };
const toLatLon = (x, y) => { const det = G.ax * G.by - G.bx * G.ay; return [G.lat0 + (G.ax * y - G.ay * x) / det, G.lon0 + (G.by * x - G.bx * y) / det]; };
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
function renderRpMap() {
  const done = S.mode === "done" && R && R.result, note = $("rpMapNote");
  if ($("rp")) $("rp").closest(".rpform").classList.toggle("done", !!done);
  // 제보를 보낸 뒤에는 지도 위 문구를 숨긴다(사람 수와 결과는 왼쪽 완료 칸과 제보 내역이 알려 준다)
  if (note) { note.hidden = !!done; if (!done) note.innerHTML = "지도를 눌러 악취가 난 곳을 찍어 주세요."; }
}
// 이 화면이 정한 제보 위치(우리 집, 현재 위치)를 3D 지도의 핀으로 보여 준다
function pin3d() {
  if (!map || S.view !== "report" || !R || !R.zone || R.out) return;
  map.contentWindow.postMessage({ type: "sumgil-pin", x: R.x, y: R.y, how: R.where === "map" ? "pick" : R.where }, location.origin);
}
addEventListener("message", e => {
  if (e.origin !== location.origin || !e.data || S.view !== "report") return;
  if (e.data.type === "sumgil-ready") pin3d();
  if (e.data.type === "sumgil-picked") pickLocal(e.data.x, e.data.y);
  if (e.data.type === "sumgil-locate") R && S.mode === "rp" ? setWhere("gps") : S.logged || modal("악취를 제보하려면 로그인해 주세요. 제보는 제보 내역에도 남아요.");
});
// 지도에 찍은 곳: 예보하는 동 안인지 보고, 동과 주소를 채운다
function pickLocal(x, y) {
  if (!R || S.mode !== "rp") return S.logged ? null : modal("악취를 제보하려면 로그인해 주세요. 제보는 제보 내역에도 남아요.");
  const z = zoneAt(x, y);
  K.seq++;
  if (!z) { Object.assign(R, { where: "map", err: "예보하는 동 밖이에요", out: true, addr: "" }); outPop(); return renderReport(); }
  Object.assign(R, { where: "map", zone: z, x, y, out: false, err: "", addr: "" }); S.zone = z;
  render(); lookupAddr(x, y);
}
const K = { seq: 0 };  // 찍은 곳 주소 찾기 순번(늦게 온 답을 버린다)
/* 찍은 곳의 주소: 공개 주소 자료(data/address.json,
   국토교통부 건축물대장·브이월드 연속지적도)에서 가장 가까운 도로명 주소(없으면 지번)를 이 기기 안에서 찾는다.
   주소는 화면에만 보여 주고 저장·전송하지 않는다. */
const AP = { road: null, jibun: null, loading: null }, NEAR_M = 120;  // 120m 안에 주소가 없으면 동 이름만
const guOf = id => id.startsWith("27230") ? "북구" : "서구";
function loadAddrPts() {
  AP.loading = AP.loading || fetch("/data/address.json").then(r => r.json()).then(j => {
    AP.road = []; AP.jibun = [];
    Object.entries(j.road).forEach(([rd, list]) => list.forEach(([m, s, x, y, d]) => AP.road.push([x, y, `대구 ${guOf(d)} ${rd} ${m}${s ? "-" + s : ""}`])));
    Object.entries(j.jibun).forEach(([d, list]) => list.forEach(([m, s, san, x, y]) => AP.jibun.push([x, y, `대구 ${guOf(d)} ${j.dongs[d]} ${san ? "산 " : ""}${m}${s ? "-" + s : ""}`])));
  }).catch(() => { /* 자료가 없으면 동 이름만 */ });
  return AP.loading;
}
function nearAddr(x, y) {
  const near = pts => { let best = null, bd = NEAR_M * NEAR_M; for (const p of pts || []) { const d = (p[0] - x) ** 2 + (p[1] - y) ** 2; if (d < bd) { bd = d; best = p[2]; } } return best; };
  return near(AP.road) || near(AP.jibun) || "";
}
async function lookupAddr(x, y) {
  const my = ++K.seq; R.addr = "주소를 확인하고 있어요…"; renderReport();
  await loadAddrPts(); const a = nearAddr(x, y);
  if (my !== K.seq || !R) return;  // 그사이 다른 곳을 찍었으면 버린다
  R.addr = a; renderReport();
}
function setWhere(w) {
  R.where = w; R.err = ""; R.out = false; R.picking = false; R.addr = ""; K.seq++;
  if (w === "home") { Object.assign(R, { x: HOME.x, y: HOME.y, zone: HOME.zone }); pin3d(); }
  else {
    R.zone = null;
    if (!window.isSecureContext || !navigator.geolocation) { R.err = "이 주소에서는 위치 기능을 쓸 수 없어요. 지도에서 골라 주세요."; R.out = true; }
    else {
      R.err = "위치를 확인하고 있어요…";
      navigator.geolocation.getCurrentPosition(p => {
        const [x, y] = toLocal(p.coords.latitude, p.coords.longitude), z = zoneAt(x, y);
        Object.assign(R, { x, y, zone: z, out: !z, err: z ? "" : "지금 있는 곳은 예보하는 동 밖이에요" });
        if (z) { S.zone = z; pin3d(); lookupAddr(x, y); } else outPop();
        renderReport();
      }, e => { Object.assign(R, { err: e.code === 1 ? "위치 권한이 없어요. 지도에서 골라 주세요." : "위치를 찾지 못했어요. 다시 누르거나 지도에서 골라 주세요.", out: true }); renderReport(); }, { timeout: 15000, maximumAge: 60000 });
    }
  }
  renderReport();
}
// 제보 보내기(POST /api/reports). 서버가 저장하고, 제보 확인 에이전트가 보고, 기준을 채우면 그 동 예보를 올린다
async function submitReport() {
  const btn = document.querySelector("#rp [data-r=submit]");
  if (btn) { btn.disabled = true; btn.textContent = "보내는 중…"; }
  const memo = ($("rpMemo").value || "").trim().slice(0, MEMO_MAX);
  const other = R.kind === "기타" ? ($("rpOther").value || "").trim().slice(0, OTHER_MAX) : "";
  const [lat, lon] = toLatLon(R.x, R.y).map(v => Math.round(v * 1e3) / 1e3);  // 약 100m로 줄여 보낸다
  let j;
  try {
    const r = await fetch("/api/reports", { method: "POST", signal: AbortSignal.timeout(60000),
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${S.token}` },
      body: JSON.stringify({ zone_id: R.zone, smell: SMELL[R.kind], strength: R.level, minutes_ago: R.when,
        place: R.place, other_smell: other || null, memo: memo || null, lat, lon }) });
    j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "제보를 보내지 못했어요. 잠시 뒤 다시 해 주세요.");
  } catch (e) {
    toast(e.name === "TimeoutError" ? "서버 응답이 늦어요. 잠시 뒤 다시 해 주세요." : e.message);
    if (btn) { btn.disabled = false; btn.textContent = "제보하기"; }
    return;
  }
  S.reports.push({ zone: R.zone, kind: R.kind, other, power: R.power, level: R.level, place: R.place, memo, at: Date.now() - R.when * 60e3, time: clock(R.when) });
  COUNT[R.zone] = { people: j.people, at: Date.now() };
  // 내 제보의 진행 단계: 서버가 정한 상태(에이전트 판단 포함)를 내 제보 목록에서 다시 받는다
  let rec = null;
  try { S.mine = await SUMGIL_PROGRESS.mine(S.token); rec = S.mine.find(x => x.created === new Date(j.report.created_at).getTime()) || null; } catch { }
  const before = j.before ?? (S.live ? lvl(R.zone, S.idx) : null);
  if (j.after != null && j.before != null && j.after !== j.before) { S.reflected = { zone: R.zone, from: S.idx }; loadForecast(); }  // 서버 예보가 바뀌었으니 다시 받는다
  const held = !!rec && SUMGIL_PROGRESS.mineState(rec).state === "hold";
  const addr = R.where === "home" ? HOME.addr : R.addr && !R.addr.endsWith("…") ? R.addr : "";  // 주소는 완료 화면에만 보여 주고 보내지 않는다
  R.result = { before, after: j.after ?? (S.live ? lvl(R.zone, S.idx) : null), count: j.people, newPerson: true, old: R.when > 30,
    now: !!j.reflected && !held, held, addr, sent: clock(0), rec };
  S.mode = "done"; render();
  // 왼쪽 3D 지도의 제보 자리에 숨길 캐릭터가 나타난다(상황은 위에서 센 값 그대로). 여기서 쓰는 정확한 자리는 이 화면과 지도 사이에서만 오간다
  if (map) map.contentWindow.postMessage({ type: "sumgil-reported", x: R.x, y: R.y, zone: R.zone, count: R.result.count, reflected: R.result.now, held, old: R.result.old }, location.origin);
}
const CHECK = `<svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>`;
const lvBadge = v => `<span class="lvbadge" style="background:${F[v]};color:${v >= 4 ? "#fff" : "#1f2328"}">${v}단계 · ${WORD[v]}</span>`;
const PG_MIN = SUMGIL_PROGRESS.MIN;  // 반영 기준 사람 수(progress.js)
// 완료 화면의 글은 모두 한 줄로 보인다: 칸보다 길면 들어갈 때까지 글자를 줄인다(직접 쓴 메모만 줄을 바꾼다)
function oneLine() {
  document.querySelectorAll(".dmain :is(.dnrows dd:not(:has(.memo-t)), .dside b, .dside small, .pgsay, .dn-note, .dn-at)").forEach(el => {
    const t = el.matches("dd") ? el.firstElementChild : el;
    t.style.fontSize = "";
    for (let f = parseFloat(getComputedStyle(t).fontSize); el.scrollWidth > el.clientWidth && f > 10; f -= .5) t.style.setProperty("font-size", `${f - .5}px`, "important");
  });
}
addEventListener("resize", oneLine); document.fonts.ready.then(oneLine);
function renderDone() {
  const r = S.reports.at(-1), x = R.result, el = $("rp"), zn = zoneName(r.zone);
  // 완료 화면에서만 내 제보는 늘 1명으로 보여 준다. 서버는 보류·걸러 낸 제보를 사람 수에서 빼므로 그때는 1을 더한다.
  // 같은 동에 30분 안에 이미 세어진 내 다른 제보가 있으면 서버가 나를 벌써 1명으로 셌으니 더하지 않는다. 실제 결과는 제보 내역이 알려 준다
  const counted = (S.mine || []).some(m => m.zone === r.zone && (!x.rec || m.id !== x.rec.id) && ["pending", "applied"].includes(m.status) && Date.now() - m.at < 1800e3);
  const mineIn = counted || (!x.held && !x.off);
  const n = Math.max(1, x.count + (mineIn ? 0 : 1)), lvNow = x.after;
  // 오른쪽 칸 "같은 동 제보" 설명. 위 진행 단계와 겹치지 않게 몇 명 더인지와 예외 상황만 말한다
  const cnt = x.held ? "관리자가 확인하고 있어요"
    : x.off ? "관리자가 확인했고 예보에는 반영하지 않았어요"
    : x.old ? "30분보다 전 악취라 사람 수에 넣지 않아요"
    : x.now ? "이번 제보로 예보에 반영됐어요"
    : reflectedAt(r.zone, nowIdx()) ? "이미 예보에 반영된 동네예요"
    : n < PG_MIN ? `${PG_MIN - n}명 더 모이면 반영돼요`
    : "관리자가 확인하고 있어요";
  const fc = lvNow == null ? `<b>자료 없음</b>` : x.after !== x.before
    ? `<span class="lvchg">${lvBadge(x.before)}<span class="muted">→</span>${lvBadge(x.after)}</span><small>제보 반영으로 앞으로 3시간 ${x.after > x.before ? "올렸어요" : "내렸어요"}</small>`
    : lvBadge(lvNow);
  const ago = x.old ? "" : ` (${r.time === x.sent ? "지금" : agoText(Math.round((Date.now() - r.at) / 60e3))})`;
  el.innerHTML = `
    <div class="dcard dmain">
      <div class="dn-head"><div class="dn-title"><img class="dn-char" src="/brand/mascot/wave.webp" alt=""><span class="dn-ok">${CHECK}</span><h2>제보가 접수됐어요</h2></div><span class="muted dn-at">접수 시각 ${x.sent} · ${zn}</span></div>
      ${x.rec ? `<div class="pgbox"><div class="pgtop"><b>진행 상황</b></div>
        ${mySteps(x.rec)}</div>` : ""}
      <div class="dtwo">
        <section class="dbox"><small>내가 보낸 것</small>
          <dl class="dnrows">
            <div><dt>냄새 종류</dt><dd><b>${r.other ? `기타(${esc(r.other)})` : r.kind}</b></dd></div>
            <div><dt>세기</dt><dd>${lvBadge(r.level)}</dd></div>
            <div><dt>시각</dt><dd><b>${r.time}${ago}</b></dd></div>
            <div><dt>느낀 곳</dt><dd><b>${PLACES.find(p => p[0] === r.place)[1]}</b></dd></div>
            ${x.addr ? `<div><dt>위치</dt><dd><b>${esc(x.addr.replace(/^대구 /, ""))} 근처</b></dd></div>` : ""}
            ${r.memo ? `<div><dt>메모</dt><dd><span class="memo-t">${esc(r.memo)}</span></dd></div>` : ""}
          </dl>
        </section>
        <section class="dbox"><small>${zn}</small>
          <div class="dside">
            <div><span class="muted">30분 안 제보</span>
              <div class="dppl" role="img" aria-label="30분 안에 제보한 사람 ${n}명, ${PG_MIN}명이면 예보에 반영">${Array.from({ length: Math.max(PG_MIN, n) }, (_, i) => `<i class="${i < n ? "on" : ""}">${i + 1}</i>`).join("")}</div>
              <b>${cnt}</b>${x.held ? "<small>결과는 제보 내역에서 볼 수 있어요</small>" : x.newPerson || x.old ? "" : `<small>한 사람이 여러 번 보내도 1명으로 세요</small>`}</div>
            <div class="dnow-fc"><span class="muted">지금 예보</span><div class="dfc">${fc}</div></div>
          </div>
        </section>
      </div>
      <p class="muted dn-note">위치는 동과 약 100m 단위로만 저장해요.${r.memo ? " 메모는 나와 숨길 관리자만 봐요." : ""}</p>
    </div>
    <div class="dn-act">
      <button class="cta" data-r="back">${zn} 예보 보기</button>
      <button class="sub-btn" data-r="again">다른 악취 제보</button>
      <button class="sub-btn" data-r="mine">제보 내역</button>
    </div>`;
  oneLine();
  el.querySelector("[data-r=back]").onclick = () => gotoView("home", r.zone);
  el.querySelector("[data-r=mine]").onclick = () => { location.href = "/screens/myreports.html"; };
  // 같은 곳에서 다른 냄새를 이어서 제보한다(위치는 그대로 둔다)
  el.querySelector("[data-r=again]").onclick = () => {
    const keep = { where: R.where, x: R.x, y: R.y, zone: R.zone, addr: R.addr };
    openReport(); Object.assign(R, keep); render(); pin3d();
  };
}

function bind() {
  $("pick").onclick = e => { e.stopPropagation(); $("pop").hidden ? openPop() : closePop(); };
  document.querySelectorAll("[data-act]").forEach(b => b.onclick = () => act(b.dataset.act, b.dataset.t));
}
function toast(msg) { const t = $("toast"); t.textContent = msg; t.style.opacity = 1; clearTimeout(toast.h); toast.h = setTimeout(() => t.style.opacity = 0, 2200); }
function act(a, t) {
  if (a === "home") { goZone(HOME.zone); toast("우리 집으로 이동했어요"); }
  else if (a === "consent" || (a === "login" && S.noConsent)) askConsent();
  else if (a === "login") location.href = "/screens/login.html";
  else if (a === "logout") logout();
  else if (a === "toMap") gotoView("home");
  else if (a === "reportHere") {
    if (!S.logged) return modal("악취를 제보하려면 로그인해 주세요. 제보는 제보 내역에도 남아요.");
    gotoView("report");
  }
  else if (a === "alerts") S.logged ? location.href = "/screens/alerts.html" : modal("로그인하면 우리 집 주변에 냄새가 짙어지기 전에 알려 드려요.");
  else if (a === "mine") S.logged ? location.href = "/screens/myreports.html" : modal("로그인하면 내가 제보한 냄새를 모아 보고 민원 첨부 자료를 만들 수 있어요.");
  else if (a === "need") S.logged ? alert(t) : modal(t);
}
// 로그인은 했지만 위치정보 동의가 없는 사람: 동의 창을 다시 띄우고, 동의하면 화면을 새로 연다
async function askConsent() { if (await SUMGIL_CONSENT.gate(S.noConsent, true)) location.reload(); }
function modal(desc) { if (S.noConsent) return askConsent(); $("mDesc").textContent = desc || "로그인하면 우리 집 기준 예보와 오늘 할 일도 볼 수 있어요."; $("modal").classList.add("on"); $("mYes").focus(); }
$("mNo").onclick = () => $("modal").classList.remove("on");
$("mYes").onclick = () => { location.href = "/screens/login.html"; };
addEventListener("keydown", e => { if (e.key === "Escape") $("modal").classList.remove("on"); });
function setLogged(v, zone) {
  S.logged = v; document.body.classList.toggle("logged", v); S.mode = "fc"; R = null; S.idx = nowIdx();
  if (v) {
    if (zone) goZone(zone); else act("home");
    // 제보 화면: 로그인을 확인하면 바로 제보 칸을 연다. 우리 집이 아닌 동에서 왔으면 그 동을 골라 둔다
    if (S.view === "report") { openReport(); if (zone && zone !== HOME.zone) { R.where = "map"; R.zone = zone; renderReport(); } }
  }
  else { S.zone = D.meta.defaultZone || D.zones[0].id; send({ type: "clearHome" }); send({ type: "zone", id: S.zone }); render(); }
}

// 진짜 로그인(login.html): 세션이 있으면 서버에서 우리 집을 받아 로그인한 화면으로 바꾼다
let sb = null;
// 서비스 지역(서구·북구 하단 22동) 밖의 집: 지도 칸 번호로 이웃 동 경계(data/nearby.js, 중구·달서구 등)에서 동을 찾는다. 계산 범위 밖이면 null
async function homeDong(h) {
  try {
    const m = D.meta, c = Math.floor((h.x - m.x0) / m.res), r = Math.floor((h.y - m.y0) / m.res);
    if (c < 0 || r < 0 || c >= m.nx || r >= m.ny) return null;
    const t = await (await fetch("/data/nearby.js")).text(), N = JSON.parse(t.slice(t.indexOf("{"), t.lastIndexOf("}") + 1)), i = r * m.nx + c;
    return N.dongs.find(d => { const a = d.cells || []; for (let k = 0; k < a.length; k += 2) if (i >= a[k] && i < a[k] + a[k + 1]) return true; return false; }) || null;
  } catch { return null; }
}
async function loadAccount() {
  try {
    sb = await sumgilAuth();
    const { data } = await sb.auth.getSession();
    if (!data.session) return;
    S.email = data.session.user.email || "";  // 내 메뉴 맨 위에 보인다(카카오 가입이라 없으면 우리 집 이름)
    const r = await sumgilMe(data.session.access_token);
    if (!r.ok) return;
    const me = await r.json(), { home } = me;
    if (me.role && me.role !== "resident") { await sb.auth.signOut(); return location.replace("/screens/login.html?staff=" + me.role); }  // 관리자·구청 계정은 주민 화면에 남기지 않는다
    if (!home) return location.replace("/screens/account.html");  // 집 주소를 아직 안 넣었으면(카카오로 처음 온 경우) 내 계정에서 넣는다
    const g = D.meta.geo, dl = home.lon - g.lon0, dp = home.lat - g.lat0;  // 위경도 → 지도 좌표(m), index.html 의 toLocal 과 같은 식
    HOME = { zone: home.zone_id, x: g.ax * dl + g.bx * dp, y: g.ay * dl + g.by * dp, addr: home.zone_id ? `${home.gu} ${home.zone_name}` : "서비스 지역 밖", name: home.zone_name };
    if (!home.zone_id) homeDong(HOME).then(d => { if (d) { HOME.name = d.name; HOME.addr = `${d.gu} ${d.name}`; render(); } });  // 서비스 지역 밖 집은 이웃 동 경계에서 동 이름을 찾는다
    // 위치정보 동의가 없으면 한 번 묻고, 동의하지 않으면 로그인 전처럼 지도와 예보만 보여 준다
    if (!(await SUMGIL_CONSENT.gate(data.session.user.id))) { S.noConsent = data.session.user.id; return; }
    S.token = data.session.access_token;
    setLogged(true, START_ZONE);
    // 내 제보: 새 소식 점과 제보 내역·민원 첨부 자료 화면이 쓴다
    SUMGIL_PROGRESS.mine(S.token).then(rows => { S.mine = rows; S.news = SUMGIL_PROGRESS.news(rows).length; render(); }).catch(() => { S.mine = []; S.mineErr = true; render(); });  // 못 받으면 '없어요' 대신 '불러오지 못했어요'를 보이고 20초 뒤 다시 받는다
    setInterval(refreshMine, 20e3);
  } catch { /* 서버나 키가 없으면 로그인 전 화면 그대로 둔다 */ }
  finally { S.checking = false; if (S.noConsent || (S.view === "report" && S.mode === "fc") || ["mine", "doc", "alerts", "mypage"].includes(S.view)) render(); }
}
// 관리자가 처리하면 새로 고치지 않아도 보이게 20초마다 내 제보를 다시 받는다.
// 입력 중인 제보 화면은 지우지 않으려고 완료 화면·내 제보·민원 첨부 자료일 때만 다시 그린다
async function refreshMine() {
  if (!S.token || document.hidden) return;
  try {
    const { data } = await sb.auth.getSession();  // 토큰은 1시간마다 바뀐다
    if (!data.session) return;
    S.token = data.session.access_token;
    const rows = await SUMGIL_PROGRESS.mine(S.token);
    const wasErr = S.mineErr;
    S.mine = rows; S.mineErr = false; S.news = SUMGIL_PROGRESS.news(rows).length;
    const x = R && R.result;  // 제보 화면이 아니면 R 이 없다
    if (x && x.rec) {
      const now = rows.find(r => r.id === x.rec.id);
      if (now) { const st = SUMGIL_PROGRESS.mineState(now).state; x.rec = now; x.held = st === "hold"; x.off = st === "off"; if (st === "on") x.now = true; }
    }
    if (wasErr || (S.view === "report" && S.mode === "done") || ["mine", "doc"].includes(S.view)) render();
  } catch { /* 다음 차례에 다시 받는다 */ }
}
async function logout() {
  if (sb) await sb.auth.signOut().catch(() => {});
  HOME = NO_HOME; S.token = null; S.mine = null; S.noConsent = null; SUMGIL_CONSENT.forget(); SUMGIL_MENU.clear();
  if (typeof AL !== "undefined") { AL = null; AL_ERR = false; }  // 알림 설정(alerts.js)은 다음 계정이 새로 받는다
  setLogged(false);
}
// 처음 열 때: ?dong= 으로 받은 동을 보여 준다
const QS = new URLSearchParams(location.search);
const START_ZONE = D.zones.some(z => z.id === QS.get("dong")) ? QS.get("dong") : null;
if (START_ZONE) S.zone = START_ZONE;
render(); loadLive(); if (["compare", "detail", "report"].includes(S.view)) loadForecast(); if (S.view === "report") loadAddrPts();  // 공개 주소 자료(약 2MB)를 미리 받아 둔다
loadAccount();

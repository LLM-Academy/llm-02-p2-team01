// 숨길 관리자 화면(admin*.html) 공통: 관리자 확인, 위쪽 메뉴, 기다리는 보류 알림, 제보 목록과 처리(API), 작은 도구.
// 화면마다 파일이 하나다: admin.html(주민 제보) · admin-usage.html(구청 리포트 이용) · admin-service.html(서비스 상태와 담당자 계정).
// 각 화면은 window.render 를 만들고, 이 파일을 부른 뒤 adminStart() 를 한 번 부른다.
// 관리자 계정(profiles.role = admin)으로 로그인해야 열린다. 로그인은 admin-login.html, 확인은 서버(/api/admin/me)가 한다.
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const PG = window.SUMGIL_PROGRESS, D = window.SUMGIL_DATA || { zones: [], zoneLevels: {} };
const DAY = 864e5;
const zname = id => (D.zones.find(z => z.id === id) || {}).name || SUMGIL_PROGRESS.OLD_ZONES[id] || "동 모름";  // 2026-12-13 전 제보는 옛 법정동 번호다(progress.js)
const kpi = (h, b, s, t) => `<div class="kpi"><div class="h"><span>${h}</span>${t ? `<span class="tag virt">${t}</span>` : ""}</div><b>${b}</b><span class="s">${s}</span></div>`;

const LOGIN = "/screens/admin-login.html";
var ADMIN = null;  // 로그인한 관리자의 Supabase 연결
const token = async () => (await ADMIN.auth.getSession()).data.session?.access_token;  // admin-usage·admin-service 가 progress.js 의 API 도구와 함께 쓴다
const loadScript = src => new Promise((ok, no) => { const s = document.createElement("script"); s.src = src; s.onload = ok; s.onerror = no; document.head.appendChild(s); });
async function adminAuth() {
  try {
    if (!window.supabase) await loadScript("https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2");
    const c = await (await fetch("/api/config")).json();
    const sb = supabase.createClient(c.supabaseUrl, c.publishableKey, { auth: { storageKey: "sumgil-admin" } });  // 주민·구청 로그인과 섞이지 않게 저장 이름을 따로 쓴다
    const { data } = await sb.auth.getSession();
    if (!data.session) { location.replace(LOGIN); return false; }
    const r = await fetch("/api/admin/me", { headers: { Authorization: `Bearer ${data.session.access_token}` } });
    if (!r.ok) { location.replace(LOGIN + "?need=admin"); return false; }
    ADMIN = sb; return true;
  } catch { location.replace(LOGIN); return false; }
}
// 관리자 API. body 가 있으면 POST. { ok, status, msg, data }
async function adminApi(path, body) {
  try {
    const { data } = await ADMIN.auth.getSession();
    if (!data.session) { location.replace(LOGIN); return { ok: false, status: 401, data: {} }; }
    const r = await fetch(path, { method: body ? "POST" : "GET", body: body ? JSON.stringify(body) : undefined, signal: AbortSignal.timeout(30000),
      headers: { Authorization: `Bearer ${data.session.access_token}`, ...(body ? { "Content-Type": "application/json" } : {}) } });
    let d = {}; try { d = await r.json(); } catch { /* 본문 없음 */ }
    if (r.status === 401 || r.status === 403) location.replace(LOGIN + (r.status === 403 ? "?need=admin" : ""));
    return { ok: r.ok, status: r.status, data: d, msg: typeof d.detail === "string" ? d.detail : "" };
  } catch { return { ok: false, status: 0, data: {}, msg: "서버에 연결하지 못했어요. 잠시 뒤 다시 해 주세요." }; }
}

/* ── 제보: 목록과 처리. 제보한 사람의 계정·주소·좌표는 서버가 주지 않고 화면에도 넣지 않는다 ── */
const SMELL = { ironing: "다림질·탄 냄새", burnt: "타는 냄새", sewage: "하수·분뇨 냄새", food: "음식물 썩는 냄새", chemical: "화학약품 냄새", other: "기타" };
const OPEN = ["pending", "held", "filtered"];  // 관리자가 처리할 수 있는 상태(backend/odor_reports.py 와 같다)
let REPS = { at: 0, rows: [], need: 3, days: 7, err: "" };
async function loadReports(days = REPS.days) {
  if (Date.now() - REPS.at < 30000 && days === REPS.days) return REPS;  // 화면을 다시 그릴 때마다 묻지 않는다
  const r = await adminApi(`/api/admin/reports?status=all&days=${days}`);
  REPS = r.ok ? { at: Date.now(), rows: r.data.reports || [], need: r.data.need, days, err: "" } : { ...REPS, at: Date.now(), days, err: r.msg || "제보 목록을 불러오지 못했어요." };
  return REPS;
}
// action: apply(예보에 반영) · dismiss(반영 안 함, reason 필수) · restore(되살리기). { ok, status, msg }
async function handleReports(ids, action, level, note, reason) {
  REPS.at = 0;
  return adminApi("/api/admin/reports/handle", { ids, action, ...(level ? { level } : {}), ...(note ? { note } : {}), ...(action === "dismiss" && reason ? { reason } : {}) });
}
// 반영하지 않은 이유의 종류(서버 backend/report_check.py REASONS 와 같다). 구청 리포트에는 이 종류별 건수만 간다
const REASONS = { below_need: "기준(같은 동 30분 안 3명)에 못 미침", data_mismatch: "바람 방향·센서 값과 맞지 않음",
  duplicate: "같은 사람·같은 집의 중복 제보", unrelated: "악취와 관계없는 내용", other: "기타(확인 불가)" };
// 보류한 제보(오래 기다린 것부터). days: 며칠 지났는지
const holds = () => REPS.rows.filter(r => r.status === "held").map(r => ({ ...r, days: Math.floor((Date.now() - new Date(r.created_at)) / DAY) })).sort((a, b) => b.days - a.days);

const PAGES = [["admin.html", "주민 제보"], ["admin-usage.html", "구청 리포트 이용"], ["admin-service.html", "서비스 상태 · 계정"]];
function adminChrome() {
  const page = location.pathname.split("/").pop(), here = page.replace("admin-report.html", "admin.html"), h = holds(), late = h.filter(x => x.days >= 1);
  $("nav").innerHTML = PAGES.map(([f, w]) => `<a href="/screens/${f}" ${f === here ? 'aria-current="page"' : ""}>${w}${f === "admin.html" && h.length ? `<em title="보류한 제보">${h.length}</em>` : ""}</a>`).join("");
  // 보류가 있으면 어느 화면에서든 맨 위에 알린다. 하루를 넘긴 것이 있으면 더 눈에 띄게
  const a = $("alert");
  a.hidden = !h.length || here === "admin.html";  // 제보 목록·상세에서는 탭 숫자와 숫자 칸이 같은 것을 알려 준다
  if (h.length) {
    a.className = "alert" + (late.length ? " late" : "");
    a.innerHTML = `<span><b>보류한 제보 ${h.length}건</b>이 기다리고 있어요.` +
      (late.length ? ` 그중 ${late.length}건은 하루를 넘겼고, 가장 오래된 것은 ${h[0].days}일 지났어요.` : "") + `</span>` +
      (here === "admin.html" ? "" : `<a href="/screens/admin.html">확인하러 가기 →</a>`);
  }
}
async function adminStart() {
  if (!(await adminAuth())) return;
  document.documentElement.classList.remove("locked");
  const out = document.createElement("a"); out.href = LOGIN; out.textContent = "로그아웃";
  out.onclick = async e => { e.preventDefault(); await ADMIN.auth.signOut(); location.replace(LOGIN); };
  document.querySelector(".top .right").appendChild(out);
  const draw = async () => { await loadReports(); adminChrome(); window.render(); };
  // 새 제보는 서버에 쌓이니 1분마다 다시 받는다(입력 중인 메모는 R.note 에 남아 있다)
  setInterval(() => { if (!document.hidden) { REPS.at = 0; draw(); } }, 60e3);
  window.redraw = draw; await draw();
  if (window.afterLogin) window.afterLogin();  // admin-usage·admin-service 가 로그인 뒤 자기 자료를 받는다
}

/* ── 제보 목록(admin.html)과 제보 상세(admin-report.html)가 같이 쓰는 글자·단계 도구 ── */
const STATUS = { pending: "대기", held: "보류", filtered: "AI가 걸러 냄", applied: "반영됨", dismissed: "반영 안 함", canceled: "취소된 제보" };
const STCLS = { held: "hold", filtered: "filt", applied: "on" };
const VERDICT = { ok: ["믿을 만함", "ok"], suspect: ["의심", "bad"], unsure: ["확인 필요", "hold"] };
const STRENGTH = ["", "거의 없음", "약함", "보통", "짙음", "매우 짙음"];  // 지도 예보와 같은 1~5단계
const KST = new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
const when = t => { if (!t) return "-"; const p = Object.fromEntries(KST.formatToParts(new Date(t)).map(x => [x.type, x.value])); return `${+p.month}/${+p.day} ${p.hour}:${p.minute}`; };  // 한국 시간
const smell = r => SMELL[r.smell] || r.smell;
const zoneOf = r => (r.zones && r.zones.name) || zname(r.zone_id);
const stTag = r => `<span class="tag ${STCLS[r.status] || ""}">${STATUS[r.status] || esc(r.status)}</span>`;
const vTag = r => r.ai_verdict && VERDICT[r.ai_verdict] ? `<span class="tag ${VERDICT[r.ai_verdict][1]}">${VERDICT[r.ai_verdict][0]}</span>` : `<span class="sub">-</span>`;
const lv = n => (n ? `${n}단계` : "-");
// 세기와 그때 예보를 같은 모양(색 · 숫자 · 이름)으로. 색은 /levels.css
const lvTag = n => (n ? `<span class="lvt"><i style="background:var(--l${n})"></i>${n} ${STRENGTH[n]}</span>` : "-");
// 처리할 제보가 접수 뒤 얼마나 기다렸는지
function waited(r) {
  const m = Math.max(0, Math.floor((Date.now() - new Date(r.created_at)) / 6e4));
  return { m, txt: m < 60 ? `${m}분` : m < 1440 ? `${Math.floor(m / 60)}시간` : `${Math.floor(m / 1440)}일`, late: m >= 1440 };
}

// 지금 예보 단계(⑤ 예보 반영에서 접수 때 단계와 견준다). /api/forecast 는 누구나 보는 동 단위 예측이다
let NOWLV = null;
async function loadNow() {
  try {
    const d = await (await fetch("/api/forecast", { signal: AbortSignal.timeout(60000) })).json(), now = Date.now();
    NOWLV = Object.fromEntries(d.zones.map(z => { const past = z.hours.filter(h => new Date(h.target_at) <= now); return [z.zone_id, (past.at(-1) || z.hours[0] || {}).risk]; }));
    render();
  } catch { /* 지금 단계 없이 접수 때 단계만 보여 준다 */ }
}

function factsHtml(f) {
  if (!f) return "";
  const rows = [];
  if (f.sensor) rows.push(["악취 센서", esc(f.sensor)]);
  if (f.wind) rows.push(["그때 바람", esc(f.wind)]);
  if ((f.upwind_sources_percent || []).length) rows.push(["바람 위쪽 배출원", f.upwind_sources_percent.map(([n, v]) => `${esc(n)} ${esc(v)}%`).join(" · ") + " <small>· 종류별 비율</small>"]);
  if (f.forecast_level_now != null) rows.push(["그때 예보", `${esc(f.forecast_level_now)}단계 <small>· 예측</small>`]);
  if (f.data_support) rows.push(["자료와 맞는지", esc(f.data_support)]);
  return rows.length ? `<ul class="facts">${rows.map(([h, v]) => `<li><small>${h}</small><span>${v}</span></li>`).join("")}</ul>` : "";
}
function stepsHtml(r) {
  const ai = !!(r.ai_verdict || r.ai_reason || r.ai_facts), judged = ai || r.status !== "pending", byAdmin = r.handled_by === "admin", applied = r.status === "applied";
  const now = NOWLV && NOWLV[r.zone_id];
  const S = [
    ["접수", true, when(r.created_at), `냄새가 난 시각 ${when(r.occurred_at)}`],
    ["AI 확인", ai, "", ai ? factsHtml(r.ai_facts) + (r.ai_reason ? `<p>${esc(r.ai_reason)}</p>` : "") : `<p>AI가 확인한 기록이 없어요.</p>`],
    ["판정", judged, "", `<p>${stTag(r)}${r.ai_verdict ? ` <small class="sub">AI 판단</small> ${vTag(r)}` : ""}</p>`],
    ["관리자 처리", byAdmin, byAdmin ? when(r.handled_at) : "", byAdmin ? `<p>관리자가 처리했어요.${r.handle_note ? ` 메모: ${esc(r.handle_note)}` : ""}</p>`
      : r.handled_by === "auto" ? `<p>기준을 채워 자동으로 처리됐어요(${when(r.handled_at)}). 관리자가 할 일은 없어요.</p>`
      : r.status === "canceled" ? `<p>주민이 제보를 취소했어요(${when(r.handled_at)}). 관리자가 할 일은 없어요.</p>`
      : `<p>${OPEN.includes(r.status) ? "아직 처리하지 않았어요." : "-"}${r.handle_note ? ` ${esc(r.handle_note)}` : ""}</p>`],
    ["예보 반영", applied, "", applied ? `<p>접수 때 ${lv(r.forecast_risk)} → 지금 ${now ? lv(now) : "확인 중"} <small class="sub">· 예측 · 반영하면 2시간 동안 올려요</small></p>`
      : `<p>예보에 반영되지 않았어요. 접수 때 예보는 ${lv(r.forecast_risk)}(예측)였어요.</p>`],
  ];
  return `<ol class="steps5">${S.map(([n, done, t, body], i) => `<li class="${done ? "done" : ""}"><i>${i + 1}</i><div><b>${n}${t ? `<time>${t}</time>` : ""}</b>${body.startsWith("<") ? body : `<p>${body}</p>`}</div></li>`).join("")}</ol>`;
}

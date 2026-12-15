// 숨길 관리자 화면(admin*.html) 공통: 관리자 확인, 위쪽 메뉴, 기다리는 보류 알림, 제보 목록과 처리(API), 작은 도구.
// 화면마다 파일이 하나다: admin.html(제보 관리) · admin-usage.html(리포트 이용 현황) · admin-service.html(시스템 관리: 서비스 상태와 담당자 계정).
// 각 화면은 window.render 를 만들고, 이 파일을 부른 뒤 adminStart() 를 한 번 부른다.
// 관리자 계정(profiles.role = admin)으로 로그인해야 열린다. 로그인은 admin-login.html, 확인은 서버(/api/admin/me)가 한다.
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const PG = window.SUMGIL_PROGRESS, D = window.SUMGIL_DATA || { zones: [], zoneLevels: {} };
const DAY = 864e5;
const zname = id => (D.zones.find(z => z.id === id) || {}).name || SUMGIL_PROGRESS.OLD_ZONES[id] || "동 모름";  // 2026-12-13 전 제보는 옛 법정동 번호다(progress.js)
const kpi = (h, b, s, t) => `<div class="kpi"><div class="h"><span>${h}</span>${t ? `<span class="tag virt">${t}</span>` : ""}</div><b>${b}</b><span class="s">${s}</span></div>`;

// 요약 숫자 카운트업: 처음 열 때는 0에서, 숫자가 바뀌면 이전 숫자에서 올라간다(같으면 그대로). 움직임을 줄인 설정이면 바로 보여 준다
const KPI_SEEN = {};
let KPI_RAF = 0;
function countUp(box) {
  const reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches, jobs = [];
  box.querySelectorAll(".kpi").forEach(k => {
    const key = k.querySelector(".h span").textContent, b = k.querySelector("b"), node = b.firstChild, to = parseInt(node.textContent, 10);
    if (isNaN(to)) return;
    const from = key in KPI_SEEN ? KPI_SEEN[key] : 0;
    KPI_SEEN[key] = to;
    if (!reduce && from !== to) { node.textContent = from; jobs.push({ node, from, to }); }
  });
  cancelAnimationFrame(KPI_RAF);
  if (!jobs.length) return;
  const t0 = performance.now(), dur = 900;
  const step = now => {
    const p = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - p, 3);
    jobs.forEach(j => { j.node.textContent = Math.round(j.from + (j.to - j.from) * e); });
    if (p < 1) KPI_RAF = requestAnimationFrame(step);
  };
  KPI_RAF = requestAnimationFrame(step);
}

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
// 서버가 주는 가장 긴 기간(90일)을 늘 받는다. 처리할 제보(대기·보류·걸러 냄)는 기간과 상관없이 보여 주고,
// 목록과 위 카드는 days(목록에서 고른 기간) 안에 들어온 제보만 본다(inView). 90일보다 오래된 처리할 제보는 서버가 주지 않는다
const KEEP_DAYS = 90;
let REPS = { at: 0, rows: [], need: 3, days: 7, err: "" };
const inView = r => Date.now() - new Date(r.created_at) < REPS.days * DAY;
async function loadReports(days = REPS.days) {
  if (Date.now() - REPS.at < 30000) return (REPS.days = days, REPS);  // 화면을 다시 그릴 때마다 묻지 않는다. 기간만 바꾸면 받은 것을 다시 거른다
  const r = await adminApi(`/api/admin/reports?status=all&days=${KEEP_DAYS}`);
  REPS = r.ok ? { at: Date.now(), rows: r.data.reports || [], need: r.data.need, days, err: "" } : { ...REPS, at: Date.now(), days, err: r.msg || "제보 목록을 불러오지 못했어요." };
  return REPS;
}
// action: apply(제보 반영) · dismiss(제보 거절, reason 필수) · restore(대기로 돌리기) · withdraw(제보 반영 철회, reason 필수). { ok, status, msg }
async function handleReports(ids, action, level, note, reason) {
  REPS.at = 0;
  return adminApi("/api/admin/reports/handle", { ids, action, ...(level ? { level } : {}), ...(note ? { note } : {}), ...((action === "dismiss" || action === "withdraw") && reason ? { reason } : {}) });
}
// 반영하지 않은 이유의 종류(서버 backend/report_check.py REASONS 와 같다). 구청 리포트에는 이 종류별 건수만 간다
const REASONS = { below_need: "반영 기준에 못 미침", data_mismatch: "바람 방향·센서 값과 맞지 않음",
  duplicate: "같은 사람·같은 집의 중복 제보", unrelated: "악취와 관계없는 내용", other: "기타(확인 불가)" };
// 보류한 제보(오래 기다린 것부터). days: 며칠 지났는지
const holds = () => REPS.rows.filter(r => r.status === "held").map(r => ({ ...r, days: Math.floor((Date.now() - new Date(r.created_at)) / DAY) })).sort((a, b) => b.days - a.days);

const PAGES = [["admin.html", "제보 관리"], ["admin-usage.html", "리포트 이용 현황"], ["admin-service.html", "시스템 관리"]];
function adminChrome() {
  const page = location.pathname.split("/").pop(), here = page.replace("admin-report.html", "admin.html"), h = holds(), late = h.filter(x => x.days >= 1);
  // 제보 관리 옆 숫자: 마지막으로 제보 목록을 본 뒤 새로 들어온 제보 수. 제보 목록에 들어오면 사라진다
  const SEEN = "soomgil_admin_seen_at", seen = +localStorage.getItem(SEEN) || 0, onList = page === "admin.html";
  const fresh = seen ? (REPS.rows || []).filter(r => new Date(r.created_at).getTime() > seen).length : 0;
  if (onList || !seen) localStorage.setItem(SEEN, String(Date.now()));  // 목록을 보는 중이거나 처음이면 지금까지를 본 것으로 친다
  $("nav").innerHTML = PAGES.map(([f, w]) => `<a href="/screens/${f}" ${f === here ? 'aria-current="page"' : ""}>${w}${f === "admin.html" && fresh && !onList ? `<em title="새로 들어온 제보">${fresh}</em>` : ""}</a>`).join("");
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
const STATUS = { pending: "대기", held: "보류", filtered: "AI가 걸러 냄", applied: "반영됨", dismissed: "제보 거절", canceled: "취소된 제보" };
const STCLS = { held: "hold", filtered: "filt", applied: "on" };
const VERDICT = { ok: ["신뢰 가능", "ok"], suspect: ["의심", "bad"], unsure: ["확인 필요", "hold"] };
const STRENGTH = ["", "거의 없음", "약함", "보통", "짙음", "매우 짙음"];  // 지도 예보와 같은 1~5단계
const KST = new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
const when = t => { if (!t) return "-"; const p = Object.fromEntries(KST.formatToParts(new Date(t)).map(x => [x.type, x.value])); return `${+p.month}/${+p.day} ${p.hour}:${p.minute}`; };  // 한국 시간
const smell = r => SMELL[r.smell] || r.smell;
const zoneOf = r => (r.zones && r.zones.name) || zname(r.zone_id);
const stTag = r => `<span class="tag ${STCLS[r.status] || ""}">${STATUS[r.status] || esc(r.status)}</span>`;
// AI 판단 결과 한 단어. 판단은 없는데 AI 기록(이유·근거)만 있으면 AI가 답하지 못한 것이라 "확인 필요"로 보여 준다
const vTag = r => r.ai_verdict && VERDICT[r.ai_verdict] ? `<span class="tag ${VERDICT[r.ai_verdict][1]}">${VERDICT[r.ai_verdict][0]}</span>`
  : (r.ai_reason || r.ai_facts) ? `<span class="tag hold">확인 필요</span>` : `<span class="sub">-</span>`;
const lv = n => (n ? `${n}단계` : "-");
// 세기와 제보 당시 예보를 같은 모양(색 · 숫자 · 이름)으로. 색은 /levels.css
const lvTag = n => (n ? `<span class="lvt"><i style="background:var(--l${n})"></i>${STRENGTH[n]}</span>` : "-");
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
  // 두 칸씩 나란히(센서 · 바람 / 예보 · 자료와 맞는지), 배출원은 한 줄 전체
  const rows = [];
  if (f.sensor) rows.push(["악취 센서", esc(f.sensor)]);
  if (f.wind) rows.push(["제보 당시 바람", esc(f.wind)]);
  if (f.forecast_level_now != null) rows.push(["제보 당시 예보", `${esc(f.forecast_level_now)}단계 · 예측`]);
  if (f.data_support) rows.push(["자료와 맞는지", `<b>${esc(f.data_support)}</b>`]);
  if ((f.upwind_sources_percent || []).length) rows.push(["바람 위쪽 배출원 (종류별 비율)", f.upwind_sources_percent.map(([n, v]) => `${esc(n)} ${esc(v)}%`).join(" · "), "w"]);
  return rows.length ? `<dl class="fgrid">${rows.map(([h, v, w]) => `<div${w ? ' class="w"' : ""}><dt>${h}</dt><dd>${v}</dd></div>`).join("")}</dl>` : "";
}
// 제보 상세 표의 AI 판단 칸: 판정(크게) + 이유, 근거 칸 3개, 배출원 비율 막대
const SRC_COLORS = ["#1d4f7a", "#2a9d8f", "#e9a23b", "#c2410c", "#7c5cbf"], SRC_TEXT = ["#fff", "#fff", "#1b2430", "#fff", "#fff"];
function aiCell(r, reason) {
  const f = r.ai_facts || {}, sup = f.data_support, src = f.upwind_sources_percent || [];
  const cells = [["악취 센서", f.sensor], ["제보 당시 바람", f.wind], ["자료와 맞는지", sup, /안 맞/.test(sup || "")]].filter(c => c[1]);
  // AI가 이유 문장을 못 줬을 때(서버가 답을 못 받은 경우)는 센서·배출원 값으로 한 줄 요약을 만들어 판정 옆에 둔다
  const sens = f.sensor || "", hi = /^냄새 의심\(/.test(sens), lo = sens === "냄새 의심 아님";
  const sum = src.length ? (lo ? "센서 수치는 평소 수준이지만 바람 방향이 배출원과 맞아요." : hi ? "센서 수치가 높고 바람 방향도 배출원과 맞아요." : "바람 방향이 배출원과 맞아요.")
    : lo ? "센서 수치는 평소 수준이고 바람 위쪽에 배출원도 없어요." : hi ? "센서 수치는 높지만 바람 위쪽에 배출원은 없어요."
    : sens ? "센서 자료가 없어 AI가 판단하지 못했어요." : r.ai_verdict && r.ai_verdict !== "unsure" ? "" : "AI가 판단하지 못해 관리자 확인이 필요해요.";
  return `<div class="aitop">${vTag(r)}${reason || (sum ? `<em>${sum}</em>` : "")}</div>`
    + (cells.length ? `<div class="aigrid">${cells.map(([h, v, bad]) => `<div class="c${bad ? " bad" : ""}"><span>${h}</span><b>${esc(v)}</b></div>`).join("")}</div>` : "")
    + (src.length ? `<div class="aisrc">바람 위쪽 배출원 (종류별 비율)</div><div class="aibar">${src.map(([n, v], k) => `<i style="flex:${Math.max(+v || 0, 8)} 1 0;background:${SRC_COLORS[k % 5]};color:${SRC_TEXT[k % 5]}"><b>${esc(v)}%</b></i>`).join("")}</div><div class="aileg">${src.map(([n], k) => `<u><i style="background:${SRC_COLORS[k % 5]}"></i>${esc(n)}</u>`).join("")}</div>` : "");
}
// 처리 단계: 제보 상세 맨 위 가로 한 줄. ① 접수 → ② AI 확인 → ③ 관리자 처리 → ④ 예보 반영. 지금 할 단계는 파란 테두리
function hstepsHtml(r) {
  const ai = !!(r.ai_verdict || r.ai_reason || r.ai_facts), open = OPEN.includes(r.status), applied = r.status === "applied";
  // 관리자 처리 밑 문구: 지금 어떤 상황인지 한 줄로
  const state = r.status === "pending" ? "승인/거절 가능" : r.status === "held" ? "결정 필요" : r.status === "filtered" ? "AI가 걸러 냄"
    : r.status === "dismissed" ? "거절 완료" : r.status === "canceled" ? "주민 취소" : r.handled_by === "auto" ? "관리자 안 거침" : "직접 승인";
  const S = [
    ["접수", true, when(r.created_at)],
    ["AI 확인", ai, ai ? vTag(r).replace("확인 필요", "판단 불가") : "기록 없음"],
    ["관리자 처리", !open, state],
    ["예보 반영", applied, ""],
  ];
  const cur = open ? 2 : -1;
  // 끝난 제보는 마지막으로 끝난 단계 밑에 강조선. 반영된 제보는 예보 반영 밑에 "완료"
  const last = S.map(s => s[1]).lastIndexOf(true), mark = i => i === cur ? "cur" : cur === -1 && i === last ? "end" : "";
  return `<ol class="hflow">${S.map(([n, done, sub], i) => `<li class="${i === cur ? "cur" : done ? "done" : "todo"}${mark(i) ? " mark" : ""}"><b>${n}</b>${sub ? `<small>${sub}</small>` : ""}${applied && i === last ? `<em class="end">완료</em>` : ""}</li>`).join("")}</ol>`;
}

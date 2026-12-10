// 숨길 관리자 화면(admin*.html) 공통: 관리자 확인, 위쪽 메뉴, 기다리는 보류 알림, 제보 목록과 처리(API), 작은 도구.
// 화면마다 파일이 하나다: admin.html(주민 제보) · admin-usage.html(구청 리포트 이용) · admin-service.html(서비스 상태와 담당자 계정).
// 각 화면은 window.render 를 만들고, 이 파일을 부른 뒤 adminStart() 를 한 번 부른다.
// 관리자 계정(profiles.role = admin)으로 로그인해야 열린다. 로그인은 admin-login.html, 확인은 서버(/api/admin/me)가 한다.
// shortcut: 내 컴퓨터(localhost)에서는 admin-login.html 의 "시험용으로 들어가기"로 계정 없이 열 수 있다. 그때는 서버 대신 브라우저의 가상 제보(progress.js)를 쓴다.
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const PG = window.SUMGIL_PROGRESS, D = window.SUMGIL_DATA || { zones: [], zoneLevels: {} };
const DAY = 864e5;
const zname = id => (D.zones.find(z => z.id === id) || {}).name || "동 모름";
const kpi = (h, b, s, t) => `<div class="kpi"><div class="h"><span>${h}</span>${t ? `<span class="tag virt">${t}</span>` : ""}</div><b>${b}</b><span class="s">${s}</span></div>`;

const LOGIN = "/screens/admin-login.html";
const DEV = ["localhost", "127.0.0.1"].includes(location.hostname) && !!sessionStorage.getItem("sumgil-admin-dev");
var ADMIN = null;  // 로그인한 관리자의 Supabase 연결(시험용으로 들어오면 null)
const loadScript = src => new Promise((ok, no) => { const s = document.createElement("script"); s.src = src; s.onload = ok; s.onerror = no; document.head.appendChild(s); });
async function adminAuth() {
  if (DEV) return true;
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
// 시험용: 브라우저의 가상 제보 묶음(progress.js)을 서버 응답과 같은 모양으로 바꾼다
function devReports() {
  const ST = { hold: "held", on: "applied", off: "dismissed", wait: "pending", few: "pending" }, iso = t => (t ? new Date(t).toISOString() : null);
  const DIRW = ["북", "북동", "동", "남동", "남", "남서", "서", "북서"];
  return PG.bundles().map(b => {
    const st = PG.get(b), s = st.state;
    return { id: b.key, zone_id: b.zone, zones: { name: zname(b.zone) }, smell: b.kind, strength: null, people: b.people, occurred_at: iso(b.at), created_at: iso(b.at),
      forecast_risk: b.lv || null, status: ST[s], ai_verdict: s === "hold" && st.why ? "unsure" : null, ai_reason: st.why || null,
      ai_facts: b.dir == null ? null : { wind: `${DIRW[Math.round(b.dir / 45) % 8]}풍 ${b.ws}m/s` },
      handled_by: s === "on" ? (st.auto ? "auto" : "admin") : s === "off" ? "admin" : null, handled_at: s === "on" || s === "off" ? iso(st.times[1]) : null, handle_note: st.memo || null, report_details: null };
  });
}
let REPS = { at: 0, rows: [], need: 3, days: 7, err: "" };
async function loadReports(days = REPS.days) {
  if (Date.now() - REPS.at < 30000 && days === REPS.days) return REPS;  // 화면을 다시 그릴 때마다 묻지 않는다
  if (DEV) REPS = { at: Date.now(), rows: devReports(), need: PG.MIN, days, err: "" };
  else {
    const r = await adminApi(`/api/admin/reports?status=all&days=${days}`);
    REPS = r.ok ? { at: Date.now(), rows: r.data.reports || [], need: r.data.need, days, err: "" } : { ...REPS, at: Date.now(), days, err: r.msg || "제보 목록을 불러오지 못했어요." };
  }
  return REPS;
}
// action: apply(예보에 반영) · dismiss(반영 안 함) · restore(되살리기). { ok, status, msg }
async function handleReports(ids, action, level, note) {
  REPS.at = 0;
  if (DEV) {
    ids.forEach(id => { const b = PG.bundles().find(x => x.key === id); if (b) action === "apply" ? PG.reflect(b) : action === "dismiss" ? PG.reject(b, note || PG.NOTES[0]) : PG.hold(b); });
    return { ok: true };
  }
  return adminApi("/api/admin/reports/handle", { ids, action, ...(level ? { level } : {}), ...(note ? { note } : {}) });
}
// 보류한 제보(오래 기다린 것부터). days: 며칠 지났는지
const holds = () => REPS.rows.filter(r => r.status === "held").map(r => ({ ...r, days: Math.floor((Date.now() - new Date(r.created_at)) / DAY) })).sort((a, b) => b.days - a.days);

const PAGES = [["admin.html", "주민 제보"], ["admin-usage.html", "구청 리포트 이용"], ["admin-service.html", "서비스 상태 · 계정"]];
function adminChrome() {
  const here = location.pathname.split("/").pop(), h = holds(), late = h.filter(x => x.days >= 1);
  $("nav").innerHTML = PAGES.map(([f, w]) => `<a href="/screens/${f}" ${f === here ? 'aria-current="page"' : ""}>${w}${f === "admin.html" && h.length ? `<em title="보류한 제보">${h.length}</em>` : ""}</a>`).join("");
  // 보류가 있으면 어느 화면에서든 맨 위에 알린다. 하루를 넘긴 것이 있으면 더 눈에 띄게
  const a = $("alert");
  a.hidden = !h.length;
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
  const out = document.createElement("a"); out.href = LOGIN; out.textContent = DEV ? "시험용 나가기" : "로그아웃";
  out.onclick = async e => { e.preventDefault(); if (DEV) sessionStorage.removeItem("sumgil-admin-dev"); else await ADMIN.auth.signOut(); location.replace(LOGIN); };
  document.querySelector(".top .right").appendChild(out);
  const draw = async () => { await loadReports(); adminChrome(); window.render(); };
  // 주민이 새로 제보하거나 구청이 리포트를 만들면(다른 탭) 다시 그린다
  addEventListener("storage", e => { if (e.key && e.key.startsWith("sumgil-") && PG) { PG.live.at = 0; REPS.at = 0; draw(); } });
  window.redraw = draw; await draw();
}

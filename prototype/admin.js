// 숨길 관리자 화면(admin*.html) 공통: 관리자 로그인, 위쪽 메뉴, 기다리는 보류 알림, 작은 도구.
// 화면마다 파일이 하나다: admin.html(주민 제보) · admin-usage.html(구청 리포트 이용) · admin-service.html(서비스 상태와 담당자 계정).
// 각 화면은 window.render 를 만들고, 이 파일을 부른 뒤 adminStart() 를 한 번 부른다.
// 로그인: 관리자 계정(scripts/create_admin.py, 이메일)으로 이 화면 위 작은 창에서 한다. 주민·구청 로그인과 섞이지 않게
// 세션 저장 이름(storageKey)을 따로 쓴다. 관리자인지는 서버(/api/admin/me)가 확인한다.
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const PG = window.SUMGIL_PROGRESS, D = window.SUMGIL_DATA || { zones: [], zoneLevels: {} };
const DAY = 864e5;
const zname = id => (D.zones.find(z => z.id === id) || {}).name || "동 모름";
const kpi = (h, b, s, t) => `<div class="kpi"><div class="h"><span>${h}</span>${t ? `<span class="tag">${t}</span>` : ""}</div><b>${b}</b><span class="s">${s}</span></div>`;
// 서버에서 받은 제보 묶음(보류 알림과 주민 제보 화면이 같이 쓴다)
const A = { sb: null, rows: [], bundles: [], err: "" };
const token = async () => { const { data } = await A.sb.auth.getSession(); if (!data.session) throw new Error("로그인이 필요해요."); return data.session.access_token; };
async function loadReports() {
  try { A.rows = await PG.adminReports(await token()); A.bundles = PG.bundles(A.rows); A.err = ""; }
  catch (e) { A.err = e.message; }
}
// 보류한 묶음(오래 기다린 것부터). days: 며칠 지났는지
const holds = () => A.bundles.map(b => ({ ...b, st: PG.get(b) })).filter(b => b.st.state === "hold")
  .map(b => ({ ...b, days: Math.floor((Date.now() - b.at) / DAY) })).sort((a, b) => a.at - b.at);

const PAGES = [["admin.html", "주민 제보"], ["admin-usage.html", "구청 리포트 이용"], ["admin-service.html", "서비스 상태 · 계정"]];
function adminChrome() {
  const here = location.pathname.split("/").pop(), h = holds(), late = h.filter(x => x.days >= 1);
  $("nav").innerHTML = PAGES.map(([f, w]) => `<a href="/screens/${f}" ${f === here ? 'aria-current="page"' : ""}>${w}${f === "admin.html" && h.length ? `<em title="보류한 제보">${h.length}</em>` : ""}</a>`).join("")
    + `<button class="btn ghost small" id="logout" style="margin-left:auto">로그아웃</button>`;
  $("logout").onclick = async () => { await A.sb.auth.signOut(); location.reload(); };
  // 보류가 있으면 어느 화면에서든 맨 위에 알린다. 하루를 넘긴 것이 있으면 더 눈에 띄게
  const a = $("alert");
  a.hidden = !h.length && !A.err;
  if (A.err) { a.className = "alert late"; a.textContent = `제보를 불러오지 못했어요: ${A.err}`; }
  else if (h.length) {
    a.className = "alert" + (late.length ? " late" : "");
    a.innerHTML = `<span><b>보류한 제보 ${h.length}묶음</b>이 기다리고 있어요.` +
      (late.length ? ` 그중 ${late.length}묶음은 하루를 넘겼고, 가장 오래된 것은 ${h[0].days}일 지났어요. 주민에게는 계속 "확인 중"으로 보여요.` : " 주민에게는 \"확인 중\"으로 보여요.") + `</span>` +
      (here === "admin.html" ? "" : `<a href="/screens/admin.html">확인하러 가기 →</a>`);
  }
}
// 로그인 창: 잠긴 화면(#lock) 안에 그린다
function lockForm(msg) {
  document.documentElement.classList.add("locked");
  $("lock").innerHTML = `<section class="card" style="max-width:420px;margin:40px auto">
    <h2 style="margin:0 0 6px">숨길 관리자 로그인</h2><p class="sub" style="margin:0 0 12px">관리자 계정으로만 들어올 수 있어요.</p>
    <form id="lockForm" class="form" style="grid-template-columns:1fr;border:0;padding:0;margin:0" autocomplete="on">
      <label>이메일<input id="lkEmail" type="email" autocomplete="username" required></label>
      <label>비밀번호<input id="lkPw" type="password" autocomplete="current-password" required></label>
      <button class="btn" type="submit">로그인</button></form>
    <p class="msg" id="lkMsg" role="status">${esc(msg || "")}</p></section>`;
  $("lockForm").onsubmit = async e => {
    e.preventDefault(); $("lkMsg").textContent = "확인하고 있어요…";
    const { error } = await A.sb.auth.signInWithPassword({ email: $("lkEmail").value.trim(), password: $("lkPw").value });
    if (error) { $("lkMsg").textContent = "이메일이나 비밀번호가 맞지 않아요."; return; }
    enter();
  };
  $("lkEmail").focus();
}
async function enter() {
  try {
    const r = await fetch("/api/admin/me", { headers: { Authorization: `Bearer ${await token()}` } });
    if (!r.ok) { if (r.status === 403) await A.sb.auth.signOut(); return lockForm(r.status === 403 ? "숨길 관리자 계정이 아니에요." : ""); }
  } catch { return lockForm(""); }
  document.documentElement.classList.remove("locked");
  await loadReports(); adminChrome(); window.render();
  if (window.afterLogin) window.afterLogin();
}
async function adminStart() {
  window.redraw = () => { adminChrome(); window.render(); };
  window.reload = async () => { await loadReports(); window.redraw(); };
  try {
    const c = await (await fetch("/api/config")).json();
    A.sb = supabase.createClient(c.supabaseUrl, c.publishableKey, { auth: { storageKey: "sumgil-admin" } });
  } catch { $("lock").innerHTML = `<p class="empty">서버에 연결하지 못했어요. 잠시 뒤 다시 열어 주세요.</p>`; return; }
  enter();
  setInterval(() => { if (!document.documentElement.classList.contains("locked") && !document.hidden) window.reload(); }, 60e3);  // 새 제보를 1분마다 받는다
}

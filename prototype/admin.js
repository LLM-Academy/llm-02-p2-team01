// 숨길 관리자 화면(admin*.html) 공통: 잠금, 위쪽 메뉴, 기다리는 보류 알림, 작은 도구.
// 화면마다 파일이 하나다: admin.html(주민 제보) · admin-usage.html(구청 리포트 이용) · admin-service.html(서비스 상태와 담당자 계정).
// 각 화면은 window.render 를 만들고, 이 파일을 부른 뒤 adminStart() 를 한 번 부른다.
// shortcut: 관리자 로그인이 아직 없어서 내 컴퓨터(localhost)에서만 열린다. 관리자 계정과 API가 생기면 로그인 확인으로 바꾼다.
if (["localhost", "127.0.0.1"].includes(location.hostname)) document.documentElement.classList.remove("locked");

const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const PG = window.SUMGIL_PROGRESS, D = window.SUMGIL_DATA || { zones: [], zoneLevels: {} };
const DAY = 864e5;
const zname = id => (D.zones.find(z => z.id === id) || {}).name || "동 모름";
const kpi = (h, b, s, t) => `<div class="kpi"><div class="h"><span>${h}</span>${t ? `<span class="tag virt">${t}</span>` : ""}</div><b>${b}</b><span class="s">${s}</span></div>`;
// 보류한 묶음(오래 기다린 것부터). days: 며칠 지났는지
const holds = () => PG.bundles().map(b => ({ ...b, st: PG.get(b) })).filter(b => b.st.state === "hold")
  .map(b => ({ ...b, days: Math.floor((Date.now() - b.at) / DAY) })).sort((a, b) => a.at - b.at);

const PAGES = [["admin.html", "주민 제보"], ["admin-usage.html", "구청 리포트 이용"], ["admin-service.html", "서비스 상태 · 계정"]];
function adminChrome() {
  const here = location.pathname.split("/").pop(), h = holds(), late = h.filter(x => x.days >= 1);
  $("nav").innerHTML = PAGES.map(([f, w]) => `<a href="/screens/${f}" ${f === here ? 'aria-current="page"' : ""}>${w}${f === "admin.html" && h.length ? `<em title="보류한 제보">${h.length}</em>` : ""}</a>`).join("");
  // 보류가 있으면 어느 화면에서든 맨 위에 알린다. 하루를 넘긴 것이 있으면 더 눈에 띄게
  const a = $("alert");
  a.hidden = !h.length;
  if (h.length) {
    a.className = "alert" + (late.length ? " late" : "");
    a.innerHTML = `<span><b>보류한 제보 ${h.length}묶음</b>이 기다리고 있어요.` +
      (late.length ? ` 그중 ${late.length}묶음은 하루를 넘겼고, 가장 오래된 것은 ${h[0].days}일 지났어요. 주민에게는 계속 "확인 중"으로 보여요.` : " 주민에게는 \"확인 중\"으로 보여요.") + `</span>` +
      (here === "admin.html" ? "" : `<a href="/screens/admin.html">확인하러 가기 →</a>`);
  }
}
function adminStart() {
  const draw = () => { adminChrome(); window.render(); };
  // 주민이 새로 제보하거나 구청이 리포트를 만들면(다른 탭) 다시 그린다
  addEventListener("storage", e => { if (e.key && e.key.startsWith("sumgil-")) { PG.live.at = 0; draw(); } });
  window.redraw = draw; draw();
}

// 휴대전화 머리줄의 ☰ 단추: 로그인 뒤 내 메뉴(제보 내역·알림 설정·로그아웃)를 펼치고 접는다. 보이고 숨는 것은 /mobile.css 가 정한다
(() => {
  const top = document.querySelector(".top"), menu = top && top.querySelector("#nav, #acct");
  if (!menu) return;
  const b = document.createElement("button");
  b.type = "button"; b.className = "mbtn"; b.setAttribute("aria-label", "내 메뉴"); b.setAttribute("aria-controls", menu.id); b.setAttribute("aria-expanded", "false");
  b.innerHTML = '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/></svg>';
  menu.before(b);
  const set = on => { top.classList.toggle("menu-open", on); b.setAttribute("aria-expanded", on); };
  b.onclick = e => { e.stopPropagation(); set(!top.classList.contains("menu-open")); };
  document.addEventListener("click", e => { if (!menu.contains(e.target) || e.target.closest("button, a")) set(false); });
  document.addEventListener("keydown", e => { if (e.key === "Escape") set(false); });
})();

// 휴대폰 홈 화면에 앱으로 설치(PWA)할 수 있게 서비스 워커(/sw.js)를 등록한다.
// sw.js 는 화면 파일을 저장해 두지 않으므로, 웹을 고쳐 배포하면 설치한 앱에도 바로 반영된다
// 안드로이드 앱(mobile/)의 웹뷰에는 인쇄 기능이 없어 앱의 인쇄 창(PDF로 저장)을 쓴다
if (window.SoomgilApp) window.print = () => SoomgilApp.print();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});

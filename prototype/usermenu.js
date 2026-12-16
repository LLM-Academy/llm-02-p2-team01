// 오른쪽 위 내 메뉴: 포인트 칩 + 사람 아이콘(누르면 펼침 메뉴). 첫 화면(index.html)과 주민 화면(resident.js)이 같이 쓴다.
// 포인트·연속 출석은 서버 자료가 있을 때만 숫자를 보여 주고, 없으면 "0"으로 둔다(가상 숫자를 넣지 않는다).
// 쓰는 법: el.innerHTML = SUMGIL_MENU.html({ email, place, pts, streak, news, here }); SUMGIL_MENU.bind(el, { logout });
window.SUMGIL_MENU = (() => {
  let open = false;
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const P = n => Number(n || 0).toLocaleString("ko-KR");  // 코인 그림이 포인트를 뜻해 숫자만 쓴다(1,250처럼 반점). 서버 자료가 없으면 0
  const CHEV = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>`;
  const ARROW = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>`;
  const COIN = `<svg class="um-coin" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="12" fill="#163f4f"/><circle cx="12" cy="12" r="8.6" fill="none" stroke="#7fc3cf" stroke-width="1.6"/><path d="M9.6 16.6V7.6h3.1a2.75 2.75 0 0 1 0 5.5H9.6" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  const USER = `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4.5 20c1.2-3.6 4-5.5 7.5-5.5s6.3 1.9 7.5 5.5"/></svg>`;

  const css = `
  .um { position: relative; display: flex; align-items: center; gap: 12px; }
  /* 포인트만 흰 알약에 담고, 내 메뉴 동그라미는 알약 밖 옆에 둔다(알약 안에 동그라미가 겹쳐 보이지 않게) */
  .um-pts { display: inline-flex; align-items: center; gap: 8px; height: 46px; padding: 0 18px 0 12px; border: 1px solid #e5e8eb; border-radius: 999px; background: #fff; box-shadow: 0 2px 10px rgba(22,32,42,.07); color: #16202a; font-size: 17px; font-weight: 700; text-decoration: none; white-space: nowrap; font-variant-numeric: tabular-nums; }
  .um-pts:hover { background: #f4f6f6; }
  .um-coin { width: 20px; height: 20px; display: block; flex: none; }  /* 숨길 포인트 코인: 남색 동그라미, 안쪽 밝은 테두리, 흰 P */
  .um-me { display: inline-flex; align-items: center; gap: 4px; border: 0; background: none; padding: 0; color: #56626d; cursor: pointer; }
  .um-av { position: relative; width: 40px; height: 40px; border-radius: 50%; background: #e8f0f3; color: #1e5a7a; display: grid; place-items: center; }
  .um-me:hover .um-av, .um-me[aria-expanded="true"] .um-av { background: #d6e6ed; }
  .um-me[aria-expanded="true"] > svg { transform: rotate(180deg); }
  .um-dot { position: absolute; top: 1px; right: 1px; width: 9px; height: 9px; border-radius: 50%; background: #d63b2f; box-shadow: 0 0 0 2px #fff; }
  .um-pop { position: absolute; top: calc(100% + 10px); right: 0; z-index: 60; width: 300px; background: #fff; border: 1px solid #dce3e3; border-radius: 14px; box-shadow: 0 12px 32px rgba(22,32,42,.14); padding: 8px; }
  .um-pop[hidden] { display: none; }
  .um-head { display: flex; align-items: center; gap: 10px; padding: 12px 14px 14px; border-bottom: 1px solid #eef1f1; margin-bottom: 6px; }
  .um-head b { display: block; font-size: 16px; color: #16202a; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .um-who { min-width: 0; flex: 1; }  /* 내 계정: 사람 아이콘 + 이메일(없으면 우리 집 이름) */
  .um-av.sm { width: 36px; height: 36px; flex: none; }
  .um-head small { display: block; font-size: 13px; color: #8a949c; margin-top: 2px; }
  .um-item { display: flex; align-items: center; width: 100%; padding: 11px 14px; border: 0; border-radius: 9px; background: none; color: #16202a; font-size: 15.5px; font-weight: 500; text-align: left; text-decoration: none; cursor: pointer; }
  .um-item:hover, .um-item:focus-visible { background: #f4f6f6; }
  .um-item[aria-current="page"] { color: #1e5a7a; font-weight: 800; }
  .um-item > svg, .um-item > i { margin-left: auto; color: #8a949c; }
  .um-item > i { width: 8px; height: 8px; border-radius: 50%; background: #d63b2f; }
  .um-sep { height: 1px; background: #eef1f1; margin: 6px 4px; }
  .um .um-item.um-out { color: #8a949c; }
  @media (max-width: 700px) { .um-pts { height: 38px; padding: 0 14px 0 8px; font-size: 15px; } .um-av { width: 36px; height: 36px; } }`;
  if (!document.getElementById("um-css")) { const st = document.createElement("style"); st.id = "um-css"; st.textContent = css; document.head.appendChild(st); }

  // place: 우리 집 동 이름, pts: 포인트(없으면 null), streak: 연속 출석 일수(없으면 0), news: 진행 단계가 바뀐 제보가 있는지, here: 지금 화면("mypage" | "mine" | "alerts")
  function html({ email = "", place = "", pts = null, streak = 0, news = false, here = "" } = {}) {
    const cur = k => here === k ? 'aria-current="page"' : "";
    return `<div class="um">
      <a class="um-pts" href="/screens/mypage.html" title="${pts == null ? "포인트를 불러오지 못했어요" : "내 포인트"}">${COIN}${P(pts)}</a>
      <button class="um-me" type="button" aria-haspopup="menu" aria-expanded="${open}" aria-label="내 메뉴${news ? " · 새 소식 있음" : ""}" data-um="toggle">
        <span class="um-av">${USER}${news ? '<i class="um-dot" aria-hidden="true"></i>' : ""}</span>${CHEV}</button>
      <div class="um-pop" role="menu" ${open ? "" : "hidden"}>
        <div class="um-head"><span class="um-av sm" aria-hidden="true">${USER}</span><div class="um-who"><b>${esc(email || (place ? `${place} 우리 집` : "우리 집"))}</b></div></div>
        <a class="um-item" role="menuitem" href="/screens/mypage.html" ${cur("mypage")}>내 포인트${ARROW}</a>
        <a class="um-item" role="menuitem" href="/screens/myreports.html" ${cur("mine")}>제보 내역${news ? '<i title="진행 단계가 바뀐 제보가 있어요"></i>' : ARROW}</a>
        <a class="um-item" role="menuitem" href="/screens/alerts.html" ${cur("alerts")}>알림 설정${ARROW}</a>
        <div class="um-sep" role="separator"></div>
        <button class="um-item um-out" role="menuitem" type="button" data-um="logout">로그아웃</button>
      </div></div>`;
  }
  function set(root, v) {
    open = v;
    const b = root.querySelector("[data-um=toggle]"), pop = root.querySelector(".um-pop");
    if (b) b.setAttribute("aria-expanded", v);
    if (pop) pop.hidden = !v;
  }
  function bind(root, { logout } = {}) {
    const t = root.querySelector("[data-um=toggle]");
    if (!t) return;
    t.onclick = e => { e.stopPropagation(); set(root, !open); };
    root.querySelector("[data-um=logout]").onclick = () => { set(root, false); logout && logout(); };
    root.querySelector(".um-pop").onclick = e => e.stopPropagation();
    document.removeEventListener("click", bind.out); document.removeEventListener("keydown", bind.key);
    bind.out = () => open && set(root, false);
    bind.key = e => { if (e.key === "Escape" && open) { set(root, false); t.focus(); } };
    document.addEventListener("click", bind.out); document.addEventListener("keydown", bind.key);
  }
  // 포인트·연속 출석을 서버(GET /api/me/points)에서 한 번 받아 둔다. 이 메뉴를 쓰는 모든 화면의 포인트 칩이 같은 값을 보여 준다.
  // load(token, 받은 뒤 다시 그릴 함수): 같은 토큰으로는 한 번만 부르고, 못 받으면 칩은 0 그대로다(가상 숫자를 넣지 않는다)
  let pts = null, tried = null;
  function load(token, then) {
    if (!token || tried === token) return;
    tried = token;
    fetch("/api/me/points", { headers: { Authorization: `Bearer ${token}` } }).then(r => r.ok ? r.json() : Promise.reject())
      .then(j => { pts = j; then && then(); }).catch(() => { tried = null; });  // 못 받으면 다음에 그릴 때 다시 받는다
  }
  // 로그아웃할 때 이 기기의 알림 등록도 푼다. 서버에 남은 줄은 다음에 보낼 때 지워진다(backend/alerts.py push_send 404·410)
  function forgetDevice() {
    if (window.Capacitor?.isNativePlatform?.() && localStorage.getItem("sumgil-app-push")) Capacitor.nativePromise("PushNotifications", "unregister", {}).catch(() => {});
    localStorage.removeItem("sumgil-app-push");
    return navigator.serviceWorker?.getRegistration("/sw.js").then(r => r && r.pushManager && r.pushManager.getSubscription()).then(s => s && s.unsubscribe()).catch(() => {});
  }
  const clear = () => { pts = null; tried = null; forgetDevice(); };
  return { html, bind, load, clear, forgetDevice, get pts() { return pts; } };
})();

// 주민 로그인 공통: 모든 주민 화면이 같은 설정의 Supabase 클라이언트를 쓴다.
// 로그인 화면에서 "로그인 유지"를 끄면 세션을 이 탭(sessionStorage)에만 두어 창을 닫으면 로그아웃된다.
// 이 파일보다 먼저 supabase-js(https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2)를 불러야 한다.
// 한 화면에 로그인 연결은 하나만 만든다(동의 확인 등에서 다시 불러도 /api/config 를 또 받지 않게).
// /api/config 는 공개 값(주소·공개 키)이라 이 탭(sessionStorage)에 담아 두고, 다른 화면으로 옮겨 다닐 때 다시 받지 않는다
window.sumgilConfig = async function () {
  try { const c = JSON.parse(sessionStorage.getItem("sumgil-config")); if (c && c.supabaseUrl) return c; } catch { }
  const c = await (await fetch("/api/config")).json();
  try { sessionStorage.setItem("sumgil-config", JSON.stringify(c)); } catch { }
  return c;
};
window.sumgilAuth = function () {
  return window.__sumgilSb || (window.__sumgilSb = sumgilConfig().then(c => {
    const keep = localStorage.getItem("sumgil-keep") !== "0";
    return supabase.createClient(c.supabaseUrl, c.publishableKey, { auth: { storage: keep ? localStorage : sessionStorage } });
  }).catch(e => { window.__sumgilSb = null; throw e; }));
};

// 로그인한 뒤 돌아갈 화면: 악취 제보처럼 /screens/ 안의 주민 화면에서 로그인하러 왔으면 그 화면을 이 탭에 적어 둔다.
// 카카오에서 돌아올 때(다른 사이트에서 옴)는 적어 둔 값을 그대로 쓰고, 첫 화면 등에서 왔으면 지운다.
// 카카오가 바로 돌려보내면 온 곳이 우리 사이트 첫 화면("/")처럼 보여서, 카카오에서 돌아오는 화면(account.html)은 save(false)로 지우지 않고 둔다
window.SUMGIL_NEXT = {
  save(clear = true) {
    if (!document.referrer.startsWith(location.origin + "/")) return;
    const u = new URL(document.referrer);
    if (/^\/screens\/(login|account)\.html/.test(u.pathname)) return;
    try {
      if (/^\/screens\/(?!admin|public|address_detail)/.test(u.pathname)) sessionStorage.setItem("sumgil-next", u.pathname + u.search);
      else if (clear) sessionStorage.removeItem("sumgil-next");
    } catch { }
  },
  get() { try { const n = sessionStorage.getItem("sumgil-next") || ""; return n.startsWith("/screens/") ? n : null; } catch { return null; } },
};

// 내 정보(/api/me). 서버가 잠깐 늦거나 끊기면 로그아웃된 것처럼 보이지 않게 세 번까지 다시 부른다
window.sumgilMe = async function (token) {
  for (const wait of [1000, 3000, 0]) {
    try {
      const r = await fetch("/api/me", { headers: { Authorization: `Bearer ${token}` } });
      if (r.status < 500 || !wait) return r;
    } catch (e) { if (!wait) throw e; }
    await new Promise(ok => setTimeout(ok, wait));
  }
};

// 위치정보 수집·이용 동의(시연용). 집 위치(동과 약 100m 좌표)와 제보 위치(동과 약 100m)를 하나로 묶어 받는다.
// 회원가입 때 받고, 로그인했는데 동의 기록이 없는 사람에게는 화면을 열 때 한 번 묻는다. 동의하지 않으면 로그인 전처럼 지도와 예보만 본다.
// 동의 기록은 서버(profiles.location_consent_*)가 원본이고, 이 브라우저(localStorage)에는 { 계정: { at, ver } } 로 빠르게 다시 보려고 남긴다.
window.SUMGIL_CONSENT = (() => {
  const KEY = "sumgil-loc-consent", ASKED = "sumgil-loc-asked", VER = "2026-12-11";  // 약관이 바뀌면 VER 을 올려 모두에게 다시 묻는다
  const read = () => { try { return JSON.parse(localStorage.getItem(KEY) || "{}"); } catch { return {}; } };
  const has = uid => (read()[uid] || {}).ver === VER;
  const give = uid => { const all = read(); all[uid] = { at: Date.now(), ver: VER }; try { localStorage.setItem(KEY, JSON.stringify(all)); } catch { } };
  const forget = () => sessionStorage.removeItem(ASKED);
  // 동의 창을 띄우고 고른 값을 돌려준다(true 동의)
  function ask() {
    return new Promise(done => {
      const box = document.createElement("div");
      box.setAttribute("role", "dialog"); box.setAttribute("aria-modal", "true"); box.setAttribute("aria-labelledby", "lcTitle");
      box.style.cssText = "position:fixed;inset:0;z-index:9999;display:grid;place-items:center;padding:16px;background:rgba(22,32,42,.45);font-family:inherit";
      box.innerHTML = `<div style="width:min(460px,100%);background:#fff;color:#1b2430;border-radius:14px;padding:24px 24px 20px;box-shadow:0 18px 44px rgba(22,32,42,.25);word-break:keep-all">
        <h2 id="lcTitle" style="margin:0 0 6px;font-size:20px">위치정보 수집·이용에 동의해 주세요</h2>
        <p style="margin:0 0 12px;font-size:14px;color:#5b6573">우리 집 근처 예보, 악취 제보, 알림에 위치를 써요.</p>
        <ul style="margin:0 0 14px;padding:12px 14px 12px 30px;border-radius:10px;background:#f3f5f7;font-size:14px;line-height:1.7">
          <li>집 위치는 <b>동과 대략적인 위치(약 100m)</b>만 저장해요. 주소 글자는 저장하지 않아요.</li>
          <li>제보 위치도 <b>동과 약 100m 단위</b>로만 저장해요. 제보가 예보에 반영되면 <b>그 부근을 지도에 색으로</b> 모두에게 보여 줘요. 누가 제보했는지는 보여 주지 않아요.</li>
          <li>동의하지 않으면 <b>지도와 예보만</b> 볼 수 있어요. 나중에 다시 동의할 수 있어요.</li>
        </ul>
        <div style="display:flex;gap:8px;flex-wrap:wrap;justify-content:flex-end">
          <button type="button" data-v="0" style="font:inherit;font-size:15px;cursor:pointer;border:1px solid #d5dbe0;background:#fff;color:#1b2430;border-radius:10px;padding:11px 16px">동의하지 않고 지도만 보기</button>
          <button type="button" data-v="1" style="font:inherit;font-size:15px;font-weight:700;cursor:pointer;border:0;background:#1d5a78;color:#fff;border-radius:10px;padding:11px 18px">동의하고 계속</button>
        </div>
        </div>`;
      box.addEventListener("click", e => { const b = e.target.closest("[data-v]"); if (!b) return; box.remove(); done(b.dataset.v === "1"); });
      document.body.appendChild(box); box.querySelector('[data-v="1"]').focus();
    });
  }
  // 로그인한 사람(uid) 확인: 동의했으면 true. 아직이면 이 탭에서 한 번만 묻고, again 이면 다시 묻는다
  async function gate(uid, again) {
    if (has(uid)) return true;
    let token = null;
    try { const { data } = await (await sumgilAuth()).auth.getSession(); token = data.session && data.session.access_token; } catch {}
    const auth = token ? { Authorization: `Bearer ${token}` } : null;
    // 다른 기기에서 이미 동의했으면 서버 기록을 따른다
    if (auth) { try { const r = await fetch("/api/me", { headers: auth }); if (r.ok && (await r.json()).consent_ok) { give(uid); return true; } } catch {} }
    if (!again && sessionStorage.getItem(ASKED) === uid) return false;
    const ok = await ask();
    sessionStorage.setItem(ASKED, uid);
    if (ok) { give(uid); if (auth) fetch("/api/me/consent", { method: "POST", headers: auth }).catch(() => {}); }
    return ok;
  }
  return { VER, has, give, gate, forget };
})();

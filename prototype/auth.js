// 주민 로그인 공통: 모든 주민 화면이 같은 설정의 Supabase 클라이언트를 쓴다.
// 로그인 화면에서 "로그인 유지"를 끄면 세션을 이 탭(sessionStorage)에만 두어 창을 닫으면 로그아웃된다.
// 이 파일보다 먼저 supabase-js(https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2)를 불러야 한다.
window.sumgilAuth = async function () {
  const c = await (await fetch("/api/config")).json();
  const keep = localStorage.getItem("sumgil-keep") !== "0";
  return supabase.createClient(c.supabaseUrl, c.publishableKey, { auth: { storage: keep ? localStorage : sessionStorage } });
};

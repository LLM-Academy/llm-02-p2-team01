// 시뮬레이션 기록(구청 화면 screens/public-sim.html 「시뮬레이션 저장」·「시뮬레이션 기록」, screens/public.html 리포트 작성의 「시뮬레이션 기록」이 같이 쓴다, 2026-12-16 이건협 요청).
// - 기록은 서버(/api/officer/sims, 담당자만)에 저장한다. 서버에 그 API 가 아직 없으면(404·405) 이 브라우저(localStorage)에 대신 저장하고,
//   서버가 생기면 서버 기록과 이 브라우저 기록을 함께 보여 준다. API 는 이하영 님께 요청했다(GET·POST /api/officer/sims, DELETE /api/officer/sims/{id}).
// - 기록 하나: { id, name, created_at, data }. data 는 시뮬레이션 화면이 만든 값(바람·바꾼 배출원·동별 단계·다시 열 때 쓸 입력값)이고 가정이다.
// - 리포트에 넣은 시뮬레이션은 리포트와 함께 서버에 보낸다(POST /api/officer/reports 의 sim). 서버가 아직 받지 않으면 이 브라우저에 리포트 번호별로 둔다.
// - 주민 정보·제보·위치는 담지 않는다. 사업장 이름도 담지 않는다(배출원은 종류와 동 이름).
(() => {
  const KEY = "sumgil-officer-sims", RKEY = "sumgil-officer-report-sims", API = "/api/officer/sims", MAX = 50;
  let token = async () => null;
  const read = k => { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch { return null; } };
  const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch { return false; } };
  // 서버 기록 API. 로그인 토큰이 없거나, API 가 아직 없거나(404·405), 서버에 닿지 않으면 undefined
  async function call(path, method = "GET", body) {
    const tk = await token();
    if (!tk) return undefined;
    try {
      const r = await fetch(path, { method, body: body ? JSON.stringify(body) : undefined, signal: AbortSignal.timeout(20000),
        headers: { Authorization: `Bearer ${tk}`, ...(body ? { "Content-Type": "application/json" } : {}) } });
      return r.ok ? await r.json() : undefined;
    } catch { return undefined; }
  }
  const isLocal = id => String(id).startsWith("local-");
  const newest = (a, b) => String(b.created_at).localeCompare(String(a.created_at));
  window.SimStore = {
    // 로그인 토큰을 꺼내는 함수(화면마다 로그인 방식이 같다: Supabase 담당자 세션)
    setToken(fn) { token = fn; },
    // 서버 기록 + 이 브라우저 기록, 새것부터
    async list() {
      const s = await call(API), mine = read(KEY) || [];
      return [...(Array.isArray(s) ? s : []), ...mine].sort(newest);
    },
    async save(name, data) {
      const s = await call(API, "POST", { name, data });
      if (s && s.id != null) return s;
      const rec = { id: `local-${Date.now()}`, name, data, created_at: new Date().toISOString(), local: true };
      return write(KEY, [rec, ...(read(KEY) || [])].slice(0, MAX)) ? rec : null;
    },
    async remove(id) {
      if (isLocal(id)) return write(KEY, (read(KEY) || []).filter(r => r.id !== id));
      return (await call(`${API}/${encodeURIComponent(id)}`, "DELETE")) !== undefined;
    },
    // 리포트에 넣은 시뮬레이션(서버가 리포트와 함께 돌려주지 않을 때만 쓴다)
    reportSim(rid) { return (read(RKEY) || {})[rid] || null; },
    setReportSim(rid, sim) { const m = read(RKEY) || {}; m[rid] = sim; write(RKEY, m); },
  };
})();

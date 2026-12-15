// 제보 진행 단계: 접수 → AI 확인 → 관리자 확인 → 지도에 반영. AI가 괜찮다고 본 제보는 관리자를 거치지 않고(건너뜀) 기준을 채우면 바로 반영한다. 서버(backend/odor_reports.py)가 정한 상태를 화면 말로 바꾼다.
// 서버 상태: pending 기다림 · held 보류 · filtered 제보 확인 에이전트가 거짓 의심으로 걸러 냄 · applied 지도에 반영 · dismissed 반영 안 함 · canceled 주민이 취소
// - 같은 동 · 30분 안 · 믿을 만한 제보를 낸 서로 다른 3명 이상이면 서버 코드가 바로 지도(예보)에 반영한다. 같은 계정이 30분 안에 다시 제보하면 보류다. 반영된 예보는 /api/forecast 가 준다.
// - 판단이 어렵거나 걸러 낸 제보는 숨길 관리자(admin.html)가 반영하거나, 반영하지 않거나, 되살린다.
// - 주민에게는 걸러 낸 제보도 "확인 중"으로 보이고, 에이전트 판단 이유는 관리자 화면에만 나온다.
// - 구청 화면(public.html)과 구청 리포트에는 주민 제보를 넣지 않는다.
// 개인정보 규칙: 주소와 정확한 좌표는 서버에도 없다(약 100m로 줄인 자리만 있다). 동, 냄새, 시각, 세기만 쓴다. 메모는 그 주민과 관리자만 본다.
(function () {
  const STEPS = ["접수", "AI 확인", "관리자 확인", "지도에 반영"];
  const ADMIN = 2;                      // 관리자 확인 단계 번호. AI가 괜찮다고 본 제보는 이 단계를 건너뛴다(skip)
  const MIN = 3;                        // 지도에 반영하는 기준: 믿을 만한 제보를 낸 서로 다른 사람 수(backend NEED 와 같다)
  const SEEN = "sumgil-pg-seen-v3";     // 주민이 마지막으로 본 상태 { 제보키: 상태 }. 그 뒤로 바뀌면 "새 소식"
  // 반영하지 않을 때 관리자가 고르는 이유(주민에게 보인다). 직접 쓰지 않고 고르기만 해서 사업장 이름이 들어갈 일이 없다
  const NOTES = ["내용을 확인하기 어려웠어요", "예측·바람과 많이 달라 더 지켜볼게요", "냄새 종류를 알 수 없었어요", "같은 제보가 여러 번 들어왔어요"];
  const LABEL = { wait: "확인 중", few: "반영 안 됨", hold: "보류 · 확인 중", filtered: "AI가 걸러 냄", on: "지도에 반영", off: "반영 안 함", canceled: "취소한 제보" };
  const USES = { make: "리포트 작성", copy: "글 복사", weekly: "주간 리포트 열람" };
  const SMELL = { ironing: "다림질·탄 냄새", burnt: "타는 냄새", sewage: "분뇨·하수 냄새", food: "음식물 썩는 냄새", chemical: "화학약품 냄새", other: "기타" };
  // 세기(strength)는 지도 예보와 같은 1~5단계다
  const POWER = ["", "거의 없음", "약함", "보통", "짙음", "매우 짙음"];
  const RANK = { held: 0, filtered: 1, pending: 2, dismissed: 3, applied: 4, canceled: 5 };  // 묶음 상태: 관리자가 먼저 볼 것이 앞
  const ms = t => (t ? new Date(t).getTime() : null);
  const read = k => { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch { return null; } };
  const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* 저장을 못 하면 이번 화면에서만 */ } };

  // 서버 제보 한 줄 → 화면에서 쓰는 모양
  function row(r) {
    const d0 = r.report_details, d = (Array.isArray(d0) ? d0[0] : d0) || {};
    return { id: r.id, key: `r${r.id}`, zone: r.zone_id, smell: r.smell, odd: r.smell === "other",
      kind: r.smell === "other" && d.other_smell ? `기타(${d.other_smell})` : SMELL[r.smell] || r.smell,
      power: POWER[r.strength] || "", level: r.strength || 0, strength: r.strength, at: ms(r.occurred_at), created: ms(r.created_at), lv: r.forecast_risk,
      status: r.status, handledBy: r.handled_by, handledAt: ms(r.handled_at), note: r.handle_note || "", reasonCode: r.reason_code || "",
      reason: r.ai_reason || "", verdict: r.ai_verdict, facts: r.ai_facts || null, wind: r.wind || (r.ai_facts && r.ai_facts.wind) || "",
      place: d.place, score: d.score, memo: d.memo || "" };
  }
  // 진행 단계. r: 제보 한 줄이나 묶음. step: 끝난 마지막 단계, times: 단계마다 끝난 시각, skip: 자동 반영이라 관리자 확인을 건너뛰었는지, next: 지금 기다리는 단계(없으면 step 다음)
  // AI 확인(제보 확인 에이전트)은 서버가 제보를 받을 때 바로 하므로 접수 시각과 같다
  function get(r) {
    const t0 = r.created || r.at, th = r.handledAt || t0;
    switch (r.status) {
      case "applied": return r.handledBy === "auto"
        ? { state: "on", step: 3, times: [t0, t0, null, th], skip: true, memo: "", auto: true }
        : { state: "on", step: 3, times: [t0, t0, th, th], memo: "" };
      case "dismissed": return { state: "off", step: 2, times: [t0, t0, th], memo: r.note };
      case "canceled": return { state: "canceled", step: 0, times: [t0], memo: "" };
      case "held": return { state: "hold", step: 1, times: [t0, t0], memo: "", why: r.reason };
      case "filtered": return { state: "filtered", step: 1, times: [t0, t0], memo: "", why: r.reason };
      default: return { state: Date.now() - r.at < 1800e3 ? "wait" : "few", step: 1, next: 3, times: [t0, t0], memo: "" };  // 관리자를 거치지 않고 이웃 제보를 기다린다
    }
  }
  const mineState = r => { const st = get(r); return st.state === "filtered" ? { ...st, state: "hold", why: "" } : st; };  // 주민에게 보일 상태
  const label = st => LABEL[st.state];
  function say(st) {
    return { wait: "30분 안에 같은 동 이웃 3명이 모이면 바로 반영돼요.", few: "지도에는 반영하지 않았어요. 기록은 남아 있어요.",
      hold: "관리자가 확인하고 있어요. 끝나면 알려 드려요.", on: "지도와 예보에 반영됐어요.",
      filtered: "제보 확인 에이전트가 거짓 제보로 의심해 걸렀어요. 되살리면 다시 사람 수에 넣어요.",
      off: "지도에는 반영하지 않았어요.", canceled: "취소한 제보예요. 사람 수에 넣지 않아요." }[st.state];
  }

  // 관리자 화면의 묶음: 같은 동 · 같은 냄새 · 30분 칸. 버튼 한 번이 묶음의 제보 모두에 적용된다
  function bundles(rows) {
    const by = new Map();
    rows.forEach(r => { const k = `${r.zone}|${r.kind}|${Math.floor(r.at / 1800e3)}`; if (!by.has(k)) by.set(k, []); by.get(k).push(r); });
    return [...by].map(([key, list]) => {
      const lead = [...list].sort((a, b) => RANK[a.status] - RANK[b.status] || b.created - a.created)[0];
      return { ...lead, key, reports: list, people: list.length, at: Math.min(...list.map(x => x.at)), created: Math.min(...list.map(x => x.created)) };
    }).sort((a, b) => b.at - a.at);
  }
  // 버튼마다 처리할 수 있는 제보 번호(서버 규칙과 같다)
  const CAN = { apply: ["pending", "held", "filtered", "dismissed"], restore: ["held", "filtered", "dismissed"], dismiss: ["pending", "held", "filtered"] };
  const idsFor = (b, action) => b.reports.filter(r => CAN[action].includes(r.status)).map(r => r.id);

  async function api(path, token, body) {
    const r = await fetch(path, { method: body ? "POST" : "GET", cache: "no-store", signal: AbortSignal.timeout(60000),
      headers: { Authorization: `Bearer ${token}`, ...(body ? { "Content-Type": "application/json" } : {}) }, body: body && JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw Object.assign(new Error(typeof j.detail === "string" ? j.detail : "서버에 연결하지 못했어요. 잠시 뒤 다시 해 주세요."), { status: r.status });
    return j;
  }
  // 숨길 관리자
  const adminReports = async (token, days = 30) => (await api(`/api/admin/reports?status=all&days=${days}`, token)).reports.map(row);
  const handle = (token, ids, action, note) => api("/api/admin/reports/handle", token, { ids, action, note: note || null });
  const usage = async (token, days = 28) => (await api(`/api/admin/usage?days=${days}`, token)).usage
    .map(u => ({ at: ms(u.at), type: u.kind, dept: u.department || "부서 미입력" }));
  // 주민
  const mine = async token => (await api("/api/me/reports", token)).reports.map(row);
  const cancel = (token, id) => api(`/api/me/reports/${id}/cancel`, token, {});
  // 새 소식: 전에 본 제보 가운데 상태가 바뀐 것(내가 취소한 것은 빼고)
  function news(rows) { const seen = read(SEEN) || {}; return rows.filter(r => r.status !== "canceled" && r.key in seen && seen[r.key] !== mineState(r).state).map(r => r.key); }
  function markSeen(rows) { const seen = read(SEEN) || {}; rows.forEach(r => { seen[r.key] = mineState(r).state; }); write(SEEN, seen); }

  const stamp = t => { const k = new Date(t + 9 * 3600e3), p = n => String(n).padStart(2, "0"); return `${p(k.getUTCMonth() + 1)}/${p(k.getUTCDate())} ${p(k.getUTCHours())}:${p(k.getUTCMinutes())}`; };

  // 2026-12-13 동을 법정동에서 행정동으로 바꿨다. 그 전 제보는 옛 법정동 번호를 그대로 가리켜서(서버가 옮기지 않는다) 이름만 따로 둔다
  const OLD_ZONES = { 27170101: "내당동", 27170102: "비산동", 27170103: "평리동", 27170104: "상리동", 27170105: "중리동", 27170106: "이현동",
    27170107: "원대동1가", 27170108: "원대동2가", 27170109: "원대동3가", 27230103: "고성동1가", 27230104: "고성동2가", 27230105: "고성동3가",
    27230106: "침산동", 27230107: "노원동1가", 27230108: "노원동2가", 27230109: "노원동3가", 27230117: "노곡동", 27230127: "매천동",
    27230128: "팔달동", 27230129: "금호동", 27230130: "사수동" };

  window.SUMGIL_PROGRESS = { STEPS, ADMIN, OLD_ZONES, MIN, NOTES, USES, SMELL, row, get, mineState, label, say, bundles, idsFor, api,
    adminReports, handle, usage, mine, cancel, news, markSeen, stamp };
})();

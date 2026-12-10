// 제보 진행 단계(가상): 접수 → 담당자 확인 → 현장 점검 → 처리 완료.
// 구청 화면(public.html 제보 처리 탭)에서 누른 단계를 주민 화면(report.html 완료 화면, myreports.html)이 읽는다.
//
// shortcut: 서버에 단계 표와 API가 아직 없어서 이 브라우저(localStorage)에만 남긴다. 같은 브라우저에서만 이어진다.
// 서버가 생기면 get·advance·undo·setMemo·bundles 를 API 호출로 바꾼다.
// 묶음 = 같은 동 · 30분 칸 · 같은 냄새. 버튼 한 번이 그 묶음의 주민 모두에게 반영된다.
// 개인정보 규칙: 주소·좌표·메모는 담지 않는다. 동, 냄새, 시각, 서로 다른 사람 수만 둔다.
(function () {
  const STEPS = ["접수", "담당자 확인", "현장 점검", "처리 완료"];
  const NEXT = ["확인했어요", "현장 점검했어요", "처리 완료"];   // 담당자가 누르는 버튼 글자
  const KEY = "sumgil-progress";        // { 묶음키: { step, times[], memo } }
  const FEED = "sumgil-demo-bundles";   // 이 브라우저에서 방금 한 제보 묶음(동 단위)
  const SEEN = "sumgil-pg-seen";        // 주민이 마지막으로 본 단계 { 묶음키: step }. 그 뒤로 바뀌면 "새 소식"
  const MINE = "sumgil-my-reports";     // 이 탭에서 한 내 제보(mine.js 가 sessionStorage 에 남긴다)
  // 담당자가 고르는 결과 문구. 직접 쓰지 않고 고르기만 해서 사업장 이름이 들어갈 일이 없다
  const NOTES = ["순찰 구간에 넣었어요", "현장 점검 결과 이상 없었어요", "관련 부서에 전달했어요", "계속 지켜볼게요"];
  const DAY = 864e5;
  const BISAN = "27170102", PYEONGRI = "27170103", IHYEON = "27170106";

  // 가상 기록. mine: 주민 "내 제보 내역"에도 나오는 줄. step: 처음 보여 줄 단계(담당자가 누르면 그 값이 우선).
  // d 며칠 전, hm 시각, dir·ws 그때 바람, lv 그때 예측 단계, people 30분 안 서로 다른 주민 수
  const ROWS = [
    { d: 2, hm: "21:05", kind: "다림질·탄 냄새", power: "심함", place: "out", dir: 315, ws: 1.2, lv: 4, people: 4, memo: "창문을 닫아도 냄새가 들어왔어요.", step: 1, mine: true },
    { d: 4, hm: "23:40", kind: "다림질·탄 냄새", power: "심함", place: "in", dir: 315, ws: 0.8, lv: 5, people: 6, memo: "", step: 3, note: "야간 순찰 구간에 넣었어요.", mine: true },
    { d: 5, hm: "22:15", kind: "화학약품 냄새", power: "보통", place: "out", dir: 270, ws: 1.5, lv: 4, people: 2, memo: "산책하다 맡았어요.", step: 0, mine: true },
    { d: 8, hm: "20:30", kind: "다림질·탄 냄새", power: "보통", place: "out", dir: 315, ws: 1.4, lv: 3, people: 1, memo: "", step: 1, mine: true },
    { d: 11, hm: "01:10", kind: "다림질·탄 냄새", power: "심함", place: "in", dir: 270, ws: 0.6, lv: 4, people: 3, memo: "", zone: PYEONGRI, step: 2, mine: true },
    { d: 15, hm: "07:50", kind: "분뇨·하수 냄새", power: "약함", place: "out", dir: 225, ws: 2.1, lv: 2, people: 1, memo: "", step: 3, note: "하수구 청소를 요청했어요.", mine: true },
    { d: 19, hm: "23:20", kind: "화학약품 냄새", power: "보통", place: "out", dir: 315, ws: 1.0, lv: 3, people: 2, memo: "", step: 3, mine: true },
    { d: 24, hm: "00:35", kind: "다림질·탄 냄새", power: "심함", place: "in", dir: 270, ws: 0.9, lv: 5, people: 5, memo: "자다가 냄새 때문에 깼어요.", step: 3, note: "현장을 점검하고 주의를 줬어요.", mine: true },
    { d: 27, hm: "22:50", kind: "다림질·탄 냄새", power: "보통", place: "out", dir: 315, ws: 1.3, lv: 3, people: 1, memo: "", step: 3, mine: true },
    { d: 41, hm: "21:40", kind: "음식물 썩는 냄새", power: "약함", place: "out", dir: 180, ws: 2.4, lv: 2, people: 1, memo: "", step: 3, mine: true },
    { d: 63, hm: "23:05", kind: "다림질·탄 냄새", power: "심함", place: "out", dir: 315, ws: 1.1, lv: 4, people: 3, memo: "", step: 3, mine: true },
    // 다른 주민들의 묶음(구청 화면에만 나온다)
    { d: 1, hm: "20:40", kind: "화학약품 냄새", lv: 4, people: 3, zone: PYEONGRI, step: 0 },
    { d: 1, hm: "19:10", kind: "분뇨·하수 냄새", lv: 5, people: 5, zone: IHYEON, step: 2 },
    { d: 3, hm: "22:20", kind: "다림질·탄 냄새", lv: 4, people: 4, zone: PYEONGRI, step: 3, note: "야간 순찰 구간에 넣었어요." },
  ];
  // 한국 시간 기준 d일 전 hm
  function atOf(d, hm) {
    const k = new Date(Date.now() + 9 * 3600e3), [h, m] = hm.split(":").map(Number);
    return Date.UTC(k.getUTCFullYear(), k.getUTCMonth(), k.getUTCDate() - d, h, m) - 9 * 3600e3;
  }
  const keyOf = (zone, kind, at) => `${zone}|${kind}|${Math.floor(at / 1800e3)}`;
  const read = k => { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch { return null; } };
  const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* 저장을 못 하면 이번 화면에서만 */ } };

  function virtual() {
    return ROWS.map((r, i) => { const zone = r.zone || BISAN, at = atOf(r.d, r.hm);
      return { ...r, id: `v${i}`, zone, at, key: keyOf(zone, r.kind, at), virtual: true }; });
  }
  // 가상 묶음이 처음 보여 줄 단계와 시각: 다음 날 아침부터 차례로 눌렀다고 본다
  function seed(b) {
    const k = new Date(b.at + 9 * 3600e3);
    const morning = Date.UTC(k.getUTCFullYear(), k.getUTCMonth(), k.getUTCDate() + (k.getUTCHours() < 9 ? 0 : 1), 9, 12) - 9 * 3600e3;
    const times = [b.at, morning, morning + 318 * 60e3, morning + 413 * 60e3].slice(0, (b.step || 0) + 1);
    return { step: b.step || 0, times, memo: b.note || "" };
  }
  // b: { key, at, step?, note? }
  function get(b) {
    const st = (read(KEY) || {})[b.key];
    if (st) { st.times[0] = b.at; return st; }
    return b.virtual ? seed(b) : { step: 0, times: [b.at], memo: "" };
  }
  function put(b, st) { const all = read(KEY) || {}; all[b.key] = st; write(KEY, all); }
  function advance(b) { const st = get(b); if (st.step >= 3) return st; st.step++; st.times[st.step] = Date.now(); put(b, st); return st; }
  function undo(b) { const st = get(b); if (st.step <= 0) return st; st.times.length = st.step; st.step--; put(b, st); return st; }
  function setMemo(b, memo) { const st = get(b); st.memo = String(memo || "").trim().slice(0, 60); put(b, st); return st; }

  // 주민이 방금 한 제보를 묶음으로 남긴다(report.html)
  function feed(zone, kind, at, people, lv) {
    const list = read(FEED) || [], key = keyOf(zone, kind, at), old = list.find(x => x.key === key);
    if (old) old.people = Math.max(old.people, people); else list.push({ key, zone, kind, at, people, lv });
    write(FEED, list.slice(-50));
    return key;
  }
  // 구청 화면이 보는 묶음 목록(새것부터)
  function bundles() {
    const fresh = (read(FEED) || []).map(x => ({ ...x, fresh: true }));
    const seen = new Set(fresh.map(x => x.key));
    return [...fresh, ...virtual().filter(v => !seen.has(v.key))].sort((a, b) => b.at - a.at);
  }
  // 하루 넘게 "접수"에 머문 묶음은 며칠 지났는지(구청 목록에서 먼저 보여 준다). 아니면 0
  const overdue = (b, st) => st.step === 0 ? Math.floor((Date.now() - b.at) / DAY) : 0;

  /* 주민 쪽 새 소식: 내 제보 가운데 마지막으로 본 뒤 단계가 바뀐 것 */
  function mine() {
    let own = [];
    try { own = JSON.parse(sessionStorage.getItem(MINE) || "[]").filter(r => r.key); } catch { }
    return [...own, ...virtual().filter(r => r.mine)];
  }
  function news() {
    const seen = read(SEEN) || {};
    return mine().filter(b => get(b).step > (seen[b.key] ?? (b.virtual ? b.step || 0 : 0))).map(b => b.key);
  }
  function markSeen() { const seen = read(SEEN) || {}; mine().forEach(b => { seen[b.key] = get(b).step; }); write(SEEN, seen); }

  const dept = zone => `${String(zone).startsWith("27230") ? "북구청" : "서구청"} 환경과`;   // 주민에게는 이름 대신 부서까지만
  const stamp = ms => { const k = new Date(ms + 9 * 3600e3), p = n => String(n).padStart(2, "0"); return `${p(k.getUTCMonth() + 1)}/${p(k.getUTCDate())} ${p(k.getUTCHours())}:${p(k.getUTCMinutes())}`; };

  window.SUMGIL_PROGRESS = { STEPS, NEXT, NOTES, KEY, keyOf, virtual, get, advance, undo, setMemo, feed, bundles, overdue, news, markSeen, dept, stamp };
})();

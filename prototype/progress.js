// 제보 진행 단계(가상): 접수 → 숨길 확인 → 지도에 반영 → 구청 리포트에 전달.
// 주민에게는 앞의 세 단계만 보여 준다(mine.js). 구청 리포트에 전달은 관리자 화면에서만 본다.
// 제보는 구청이 아니라 숨길(관리자 화면 admin.html)이 받는다. 주민 화면과 구청 화면(public.html)은 서로 잇지 않는다.
// - 같은 동 · 30분 안 · 서로 다른 3명 이상이면 코드가 바로 지도에 반영한다.
// - 내용이 이상하면(예측과 많이 다름, 냄새 종류를 직접 적음) 보류로 두고 관리자가 반영하거나 반영하지 않는다.
// - 지도에 반영된 묶음만 구청 리포트에 들어간다. 구청이 리포트를 쓰면 "구청 리포트에 전달"이 채워진다.
// - 구청이 리포트를 만들고 가져간 횟수도 여기에 남겨 관리자 화면이 센다.
//
// shortcut: 서버에 표와 API가 아직 없어서 이 브라우저(localStorage)에만 남긴다. 같은 브라우저에서만 이어진다.
// 서버가 생기면 get·reflect·reject·hold·sendAll·bundles·use·usage 를 API 호출로 바꾼다.
// 묶음 = 같은 동 · 30분 칸 · 같은 냄새. 버튼 한 번이 그 묶음의 주민 모두에게 반영된다.
// 개인정보 규칙: 주소·좌표·메모는 담지 않는다. 동, 냄새, 시각, 서로 다른 사람 수만 둔다.
(function () {
  const STEPS = ["접수", "숨길 확인", "지도에 반영", "구청 리포트에 전달"];
  const MIN = 3;                        // 지도에 반영하는 기준: 서로 다른 사람 수
  const KEY = "sumgil-progress-v2";     // 관리자가 바꾼 묶음 { 묶음키: { state, step, times[], memo } }
  const FEED = "sumgil-demo-bundles";   // 이 브라우저에서 방금 한 제보 묶음(동 단위)
  const SEEN = "sumgil-pg-seen-v2";     // 주민이 마지막으로 본 단계 { 묶음키: step }. 그 뒤로 바뀌면 "새 소식"
  const USE = "sumgil-report-usage";    // 구청이 리포트를 쓴 기록 [{ at, type }]
  const MINE = "sumgil-my-reports";     // 이 탭에서 한 내 제보(mine.js 가 sessionStorage 에 남긴다)
  // 반영하지 않을 때 관리자가 고르는 이유. 직접 쓰지 않고 고르기만 해서 사업장 이름이 들어갈 일이 없다
  const NOTES = ["내용을 확인하기 어려웠어요", "예측·바람과 많이 달라 더 지켜볼게요", "냄새 종류를 알 수 없었어요", "같은 제보가 여러 번 들어왔어요"];
  // 주민과 관리자에게 보이는 상태 이름
  const LABEL = { wait: "모이는 중", few: "표시만", hold: "보류 · 확인 중", on: "지도에 반영", sent: "리포트에 전달", off: "반영 안 함" };
  const USES = { make: "리포트 작성", copy: "글 복사", weekly: "주간 리포트 열람" };
  const DAY = 864e5;
  const BISAN = "27170102", PYEONGRI = "27170103", IHYEON = "27170106";

  // 가상 기록. mine: 주민 "내 제보 내역"에도 나오는 줄. 나머지는 관리자 화면에만 나온다.
  // d 며칠 전, hm 시각, dir·ws 그때 바람, lv 그때 예측 단계, people 30분 안 서로 다른 주민 수
  // flag: 보류로 둔 까닭(코드가 찾은 이상한 점). off: 관리자가 반영하지 않으며 고른 이유. sent: false 면 아직 리포트에 안 들어감
  const ROWS = [
    { d: 2, hm: "21:05", kind: "다림질·탄 냄새", power: "심함", place: "out", dir: 315, ws: 1.2, lv: 4, people: 4, memo: "창문을 닫아도 냄새가 들어왔어요.", sent: false, mine: true },
    { d: 4, hm: "23:40", kind: "다림질·탄 냄새", power: "심함", place: "in", dir: 315, ws: 0.8, lv: 5, people: 6, memo: "", mine: true },
    { d: 5, hm: "22:15", kind: "화학약품 냄새", power: "보통", place: "out", dir: 270, ws: 1.5, lv: 1, people: 3, memo: "산책하다 맡았어요.", flag: "예측은 1단계(거의 없음)인데 3명이 제보했어요", mine: true },
    { d: 8, hm: "20:30", kind: "다림질·탄 냄새", power: "보통", place: "out", dir: 315, ws: 1.4, lv: 3, people: 1, memo: "", mine: true },
    { d: 11, hm: "01:10", kind: "다림질·탄 냄새", power: "심함", place: "in", dir: 270, ws: 0.6, lv: 4, people: 3, memo: "", zone: PYEONGRI, mine: true },
    { d: 15, hm: "07:50", kind: "분뇨·하수 냄새", power: "약함", place: "out", dir: 225, ws: 2.1, lv: 2, people: 1, memo: "", mine: true },
    { d: 19, hm: "23:20", kind: "화학약품 냄새", power: "보통", place: "out", dir: 315, ws: 1.0, lv: 1, people: 4, memo: "", flag: "바람이 반대쪽으로 불던 때였어요", off: "예측·바람과 많이 달라 더 지켜볼게요", mine: true },
    { d: 24, hm: "00:35", kind: "다림질·탄 냄새", power: "심함", place: "in", dir: 270, ws: 0.9, lv: 5, people: 5, memo: "자다가 냄새 때문에 깼어요.", mine: true },
    { d: 27, hm: "22:50", kind: "다림질·탄 냄새", power: "보통", place: "out", dir: 315, ws: 1.3, lv: 3, people: 1, memo: "", mine: true },
    { d: 41, hm: "21:40", kind: "음식물 썩는 냄새", power: "약함", place: "out", dir: 180, ws: 2.4, lv: 2, people: 1, memo: "", mine: true },
    { d: 63, hm: "23:05", kind: "다림질·탄 냄새", power: "심함", place: "out", dir: 315, ws: 1.1, lv: 4, people: 3, memo: "", mine: true },
    // 다른 주민들의 묶음(관리자 화면에만 나온다)
    { d: 1, hm: "20:40", kind: "화학약품 냄새", dir: 315, ws: 1.1, lv: 4, people: 3, zone: PYEONGRI, sent: false },
    { d: 1, hm: "19:10", kind: "분뇨·하수 냄새", dir: 135, ws: 2.2, lv: 1, people: 5, zone: IHYEON, flag: "예측은 1단계(거의 없음)인데 5명이 제보했어요" },
    { d: 1, hm: "08:20", kind: "뭔지 모를 이상한 냄새", dir: 270, ws: 0.9, lv: 3, people: 3, zone: PYEONGRI, odd: true },
    { d: 3, hm: "22:20", kind: "다림질·탄 냄새", dir: 315, ws: 1.3, lv: 4, people: 4, zone: PYEONGRI },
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
  // 코드가 정한 처음 상태. 관리자가 손대면 그 값이 우선한다
  //   wait 3명을 기다리는 중(30분 안) · few 3명이 안 모여 표시만 · hold 보류 · on 지도에 반영 · off 반영 안 함
  const flagOf = b => b.flag || (b.odd ? "냄새 종류를 직접 적은 제보라 내용을 봐야 해요" : "");
  function auto(b) {
    if (b.people < MIN) return { state: Date.now() - b.at < 1800e3 ? "wait" : "few", step: 0, times: [b.at], memo: "" };
    const why = flagOf(b);
    if (why && !b.off) return { state: "hold", step: 0, times: [b.at], memo: "", why };
    const k = new Date(b.at + 9 * 3600e3);
    const morning = Date.UTC(k.getUTCFullYear(), k.getUTCMonth(), k.getUTCDate() + (k.getUTCHours() < 9 ? 0 : 1), 9, 12) - 9 * 3600e3;
    if (b.off) return { state: "off", step: 1, times: [b.at, morning], memo: b.off, why };
    const st = { state: "on", step: 2, times: [b.at, b.at + 60e3, b.at + 60e3], memo: "", auto: true };
    // 가상 기록: 다음 날 아침 리포트에 들어갔다고 본다
    if (b.virtual && b.sent !== false && morning < Date.now()) { st.step = 3; st.times[3] = morning; }
    return st;
  }
  // b: { key, at, people, flag?, odd? }
  function get(b) {
    const fed = (read(FEED) || []).find(x => x.key === b.key);   // 주민 쪽 기록에는 사람 수와 보류 까닭이 없을 수 있어 묶음 값을 덮어쓴다
    if (fed) b = { ...b, ...fed };
    const st = (read(KEY) || {})[b.key];
    if (st) { st.times[0] = b.at; st.why = flagOf(b); return st; }
    return auto(b);
  }
  function put(b, st) { const all = read(KEY) || {}; all[b.key] = st; write(KEY, all); live.at = 0; }
  // 관리자: 보류한 묶음을 지도에 반영한다
  function reflect(b) { const now = Date.now(), st = { state: "on", step: 2, times: [b.at, now, now], memo: "" }; put(b, st); return st; }
  // 관리자: 반영하지 않는다(이유를 골라 주민에게 보여 준다)
  function reject(b, memo) { const st = { state: "off", step: 1, times: [b.at, Date.now()], memo: String(memo || "").slice(0, 60) }; put(b, st); return st; }
  // 관리자: 다시 보류로 돌린다(이미 리포트에 전달된 묶음은 돌리지 않는다)
  function hold(b) { const cur = get(b); if (cur.step >= 3) return cur; const st = { state: "hold", step: 0, times: [b.at], memo: "", manual: true }; put(b, st); return st; }
  // 구청이 리포트를 쓰면 그때까지 지도에 반영된 묶음이 리포트에 들어간다. 들어간 묶음 수를 돌려준다
  function sendAll() {
    const now = Date.now(); let n = 0;
    bundles().forEach(b => { const st = get(b); if (st.state === "on" && st.step === 2) { st.step = 3; st.times[3] = now; put(b, st); n++; } });
    return n;
  }
  const label = st => LABEL[st.step === 3 ? "sent" : st.state];
  // 주민에게 보여 줄 한 줄. 구청 리포트에 들어갔는지는 주민에게 알리지 않는다(관리자 화면만 본다)
  function say(st) {
    return { wait: `같은 동에서 30분 안에 ${MIN}명이 모이면 지도에 반영돼요.`, few: `${MIN}명이 모이지 않아 지도에는 반영하지 않았어요. 기록은 남아 있어요.`,
      hold: "숨길이 내용을 확인하고 있어요. 확인이 끝나면 여기에 알려 드려요.", on: "지도와 예보에 반영됐어요.",
      off: "지도에는 반영하지 않았어요." }[st.state];
  }

  // 주민이 방금 한 제보를 묶음으로 남긴다(report.html). odd: 냄새 종류를 직접 적었는지. dir·ws: 그때 바람(관리자가 보류를 판단할 때 본다)
  function feed(zone, kind, at, people, lv, odd, dir, ws) {
    const list = read(FEED) || [], key = keyOf(zone, kind, at), old = list.find(x => x.key === key);
    if (old) old.people = Math.max(old.people, people); else list.push({ key, zone, kind, at, people, lv, odd: !!odd, dir, ws });
    write(FEED, list.slice(-50)); live.at = 0;
    const b = list.find(x => x.key === key), seen = read(SEEN) || {};
    if (seen[key] == null) { seen[key] = get(b).step; write(SEEN, seen); }   // 방금 본 단계는 새 소식이 아니다
    return key;
  }
  // 관리자 화면이 보는 묶음 목록(새것부터)
  function bundles() {
    const fresh = (read(FEED) || []).map(x => ({ ...x, fresh: true }));
    const seen = new Set(fresh.map(x => x.key));
    return [...fresh, ...virtual().filter(v => !seen.has(v.key))].sort((a, b) => b.at - a.at);
  }
  // 지도에 반영된 묶음(구청 화면과 리포트가 읽는다)
  const reflected = () => bundles().map(b => ({ ...b, st: get(b) })).filter(b => b.st.state === "on");
  // 지금 지도에서 단계를 올려 보여 줄 동: 최근 3시간 안에 반영된 묶음이 있는 곳(잠깐 기억해 둔다)
  function live() {
    if (Date.now() - live.at > 2000) { live.set = new Set(reflected().filter(b => Date.now() - b.at < 3 * 3600e3).map(b => b.zone)); live.at = Date.now(); }
    return live.set;
  }
  live.at = 0;

  /* 주민 쪽 새 소식: 내 제보 가운데 마지막으로 본 뒤 단계가 바뀐 것 */
  function mine() {
    let own = [];
    try { own = JSON.parse(sessionStorage.getItem(MINE) || "[]").filter(r => r.key); } catch { }
    return [...own, ...virtual().filter(r => r.mine)];
  }
  function news() {
    const seen = read(SEEN) || {};
    const r = s => Math.min(s, 2);   // 주민은 지도에 반영까지만 본다. 리포트 전달(3)은 새 소식이 아니다
    return mine().filter(b => { const base = seen[b.key] ?? (b.virtual ? auto(b).step : 0); return r(get(b).step) !== r(base); }).map(b => b.key);
  }
  function markSeen() { const seen = read(SEEN) || {}; mine().forEach(b => { seen[b.key] = get(b).step; }); write(SEEN, seen); }

  /* 구청이 리포트를 쓴 횟수: 리포트 작성, 글 복사, 주간 리포트 열람 */
  function use(type) { const list = read(USE) || []; list.push({ at: Date.now(), type }); write(USE, list.slice(-300)); }
  // 가상 기록(지난 4주)과 이 브라우저에서 실제로 누른 기록을 합친다. 새것부터
  function usage() {
    const seedRows = [[1, "09:20", "make"], [1, "09:24", "copy"], [2, "16:05", "make"], [3, "09:10", "weekly"], [3, "09:14", "copy"], [6, "10:30", "make"],
      [8, "14:12", "make"], [8, "14:15", "copy"], [10, "09:05", "weekly"], [13, "11:40", "make"], [17, "09:08", "weekly"], [17, "09:30", "make"], [17, "09:33", "copy"],
      [21, "15:20", "make"], [24, "09:12", "weekly"], [26, "13:05", "make"]].map(([d, hm, type], i) => ({ at: atOf(d, hm), type, dept: i % 5 === 3 ? "북구청 환경과" : "서구청 환경과", virtual: true }));
    const real = (read(USE) || []).map(x => ({ ...x, dept: "서구청 환경과" }));
    return [...real, ...seedRows].sort((a, b) => b.at - a.at);
  }

  const stamp = ms => { const k = new Date(ms + 9 * 3600e3), p = n => String(n).padStart(2, "0"); return `${p(k.getUTCMonth() + 1)}/${p(k.getUTCDate())} ${p(k.getUTCHours())}:${p(k.getUTCMinutes())}`; };

  window.SUMGIL_PROGRESS = { STEPS, MIN, NOTES, USES, KEY, keyOf, virtual, get, reflect, reject, hold, sendAll, label, say, feed, bundles, reflected, live, news, markSeen, use, usage, stamp };
})();

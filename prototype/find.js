// 첫 화면 지도(index.html)의 장소 찾기: 도로명·지번 주소(address.json), 동, 공동주택 단지·학교·병원(bldnames.json), 길 이름(layers.js),
// 역·공원·호수·유원지와 공공시설(places.json — 공공시설은 찾기에만 쓰고 지도에 이름표를 달지 않는다).
// 목록을 화면이 통째로 받아 이 기기 안에서 먼저 찾고, 잠깐 멈추면 서버 주소 찾기(/api/address/search, 브이월드에서 대구만)로 더 찾아 뒤에 붙인다.
// 검색어는 POST 본문으로만 보내고 서버는 저장하지 않는다. 지도 밖 결과는 "지도 밖"으로 보여 주기만 한다.
// 지도에 하는 일(동 고르기, 핀 꽂기)은 부르는 쪽이 넘긴 onZone(동 id)·onPoint(x, y)가 한다.

const KIND_WORD = { addr: "주소", place: "장소", zone: "동", apt: "아파트", school: "학교", hospital: "병원", road: "도로", station: "역", park: "공원", water: "호수", theme: "유원지", ri: "리",
  gov: "관공서", agency: "공공기관", library: "도서관", culture: "문화시설", sports: "체육시설", welfare: "복지시설" };
const KIND_RANK = { addr: -1, zone: 0, station: 1, theme: 1, water: 1, school: 1, hospital: 1, gov: 1, library: 1, culture: 1, park: 2, apt: 2, sports: 2, welfare: 2, agency: 2, ri: 2, road: 3 };
const LINE_WORD = { 0: "기차", 1: "1호선", 2: "2호선", 3: "3호선" };
// 종류를 가리키는 말로도 찾는다: "유원지" → 유원지 전부, "지상철" → 3호선 역
const KIND_ALIAS = { 유원지: "theme", 놀이공원: "theme", 호수: "water", 저수지: "water", 지하철: "station", 지하철역: "station", 기차역: "station",
  관공서: "gov", 공공기관: "agency", 문화시설: "culture", 체육시설: "sports", 복지시설: "welfare" };
// 행정복지센터는 옛 이름으로도 찾는다: "평리1동 주민센터", "평리1동 동사무소"
const OLD_OFFICE = ["주민센터", "동사무소"];
const WORD_ALIAS = { 지상철: "3호선", 모노레일: "3호선" };
const norm = t => t.replace(/\s+/g, "").toLowerCase();

export function createFind({ D, LY, NB, getApts, getPlaces, isPick, inMap, inDomain, toLocal, onZone, onPoint }) {
  const findIn = document.getElementById("findIn"), findList = document.getElementById("findList");
  let findIdx = null, findHits = [], findSel = 0;
  let addr = null, addrRoad = null, addrLoading = null;  // 주소 목록(약 1MB)은 찾기 칸을 처음 누를 때 받는다
  function loadAddr() {
    addrLoading = addrLoading || fetch("data/address.json").then(r => r.ok ? r.json() : null).then(j => {
      if (!j) return;
      addr = j; addrRoad = new Map(Object.keys(j.road).map(k => [norm(k), k]));
      if (findIn.value.trim()) renderFind();
    }).catch(() => { /* 주소 없이 이름만 찾는다 */ });
  }
  // "대구 서구 평리로 157", "평리로12길 5-3", "평리동 1351-1", "원대동3가 산 12" 를 읽어 그 자리를 돌려준다
  function findAddr(q) {
    if (!addr) return [];
    const k = norm(q).replace(/\(.*$/, "").replace(/^(대구광역시|대구시|대구)?(서구|북구)?/, "");
    const out = [], pick = (list, main, sub, label) => {
      let hit = list.filter(e => e[0] === main && (sub == null || e[1] === sub)), exact = hit.length > 0;
      if (!exact) {  // 없는 번지면 가까운 번지를 보여 주고 그렇다고 적는다
        const near = [...list].sort((a, b) => Math.abs(a[0] - main) - Math.abs(b[0] - main))[0];
        if (near) hit = list.filter(e => e[0] === near[0]);
      }
      hit.slice(0, 5).forEach(e => { const o = label(e); if (!exact) o.n += " · 가까운 번지"; out.push(o); });
    };
    let m = k.match(/^(.+?(?:로|길))(\d+)(?:-(\d+))?$/);
    if (m && addrRoad.has(m[1])) {
      const road = addrRoad.get(m[1]);
      pick(addr.road[road], +m[2], m[3] == null ? null : +m[3], e => ({
        n: `${road} ${e[0]}${e[1] ? "-" + e[1] : ""} (${addr.dongs[e[4]] || ""})`, k: "addr", x: e[2], y: e[3] }));
    }
    m = k.match(/^(.+?동(?:\d가)?)(산)?(\d+)(?:-(\d+))?$/);
    if (m) {
      const emd = Object.keys(addr.dongs).find(e => norm(addr.dongs[e]) === m[1]);
      if (emd) {
        const san = m[2] ? 1 : 0, list = addr.jibun[emd].filter(e => e[2] === san).map(e => [e[0], e[1], e[3], e[4]]);
        pick(list, +m[3], m[4] == null ? null : +m[4], e => ({
          n: `${addr.dongs[emd]} ${san ? "산 " : ""}${e[0]}${e[1] ? "-" + e[1] : ""}`, k: "addr", x: e[2], y: e[3] }));
      }
    }
    return out;
  }
  function buildFindIdx() {
    const out = D.zones.filter(z => z.poly).map(z => {
      let sx = 0, sy = 0; z.poly.forEach(([x, y]) => { sx += x; sy += y; });
      const [x, y] = z.labelAt || [sx / z.poly.length, sy / z.poly.length];  // labelAt 은 가장 큰 덩어리 안의 점이라 강이나 동 밖에 떨어지지 않는다
      // 동은 행정동이다. 그 안의 법정동 이름("노곡동" → 관문동, "비산동" → 비산1~7동)과 가운뎃점을 다르게 쓴 이름("내당2.3동", "내당23동")으로도 찾는다
      const alt = [...(z.legal || []), ...(z.name.includes("·") ? [".", ",", ""].map(c => z.name.replace("·", c)) : [])].map(norm);
      return { n: z.name, k: "zone", id: z.id, x, y, alt: alt.length ? alt : null };
    });
    const seen = new Set();
    getApts().forEach(([x, y, , n, , kind]) => { if (!seen.has(n)) { seen.add(n); out.push({ n, k: kind, x, y }); } });
    const PL = getPlaces();
    if (PL) {  // 지하철역·기차역("반고개역 (2호선)" — 호선으로도 찾을 수 있다), 공원·호수·유원지
      PL.stations.forEach(([n, lines, x, y]) => { if (inMap(x, y)) out.push({ n: `${n} (${lines.map(l => LINE_WORD[l]).join("·")})`, k: "station", x, y }); });
      PL.places.forEach(([n, k, x, y]) => out.push({ n, k, x, y }));
      // 공공시설(관공서·공공기관·도서관·문화·체육·복지 시설). 냄새 시설 이름이 든 곳은 자료를 만들 때 뺐다(scripts/export_places.py)
      (PL.public || []).forEach(([n, k, x, y]) => out.push({ n, k, x, y,
        alt: n.includes("행정복지센터") ? OLD_OFFICE.map(w => norm(n.replace("행정복지센터", w))) : null }));
    }
    // 길은 같은 이름 조각이 여럿이라 가장 긴 조각의 가운데 점 하나만 쓴다
    const roads = new Map();
    ((LY && LY.roadNames) || []).forEach(([n, , ...c]) => {
      let len = 0; for (let i = 2; i < c.length; i += 2) len += Math.hypot(c[i] - c[i - 2], c[i + 1] - c[i - 1]);
      const m = Math.floor(c.length / 4) * 2;
      if (!roads.has(n) || roads.get(n).len < len) roads.set(n, { n, k: "road", x: c[m], y: c[m + 1], len });
    });
    roads.forEach(r => { if (inMap(r.x, r.y)) out.push(r); });
    NB.filter(d => d.ri).forEach(d => out.push({ n: `${d.name} (${d.gu.split(" ").pop()})`, k: "ri", x: d.labelAt[0], y: d.labelAt[1] }));  // 다사읍 법정리
    out.forEach(o => { o.key = norm(o.n) + (o.alt ? "|" + o.alt.join("|") : ""); });  // 다른 이름은 '|' 뒤에 붙여 함께 찾는다
    return out;
  }
  function findSearch(q) {
    if (!findIdx || findIdx.aptN !== getApts().length) { findIdx = buildFindIdx(); findIdx.aptN = getApts().length; }  // 단지 이름은 늦게 도착할 수 있다
    let k = norm(q); if (!k) return [];
    const byAddr = findAddr(q);
    k = WORD_ALIAS[k] || k;
    const starts = o => o.key.split("|").some(w => w.startsWith(k));  // 다른 이름(옛 이름, 법정동 이름)으로 시작해도 앞에 둔다: "비산동" → 비산1~7동
    return byAddr.concat(findIdx.filter(o => o.key.includes(k) || KIND_ALIAS[k] === o.k)
      .sort((a, b) => (starts(b) - starts(a)) || (KIND_RANK[a.k] - KIND_RANK[b.k]) || (a.n.length - b.n.length))
      .slice(0, 8 - byAddr.length));
  }
  let findLocal = [], findMore = [], findSeq = 0, findTimer = 0;
  // 같은 곳을 두 번 보여 주지 않게: 괄호, 앞의 "대구 서구", 띄어쓰기를 뺀 글자로 견준다
  const findKey = n => norm(n.split(" · ").pop().replace(/\(.*?\)/g, "").replace(/^대구(광역시)?\s*(서구|북구)?/, ""));
  function renderFind() {
    const q = findIn.value.trim();
    findLocal = findSearch(q);
    clearTimeout(findTimer); const my = ++findSeq; findMore = [];
    if (norm(q).length >= 2) findTimer = setTimeout(async () => {
      let items = [];
      try { const r = await fetch("/api/address/search", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ q }) }); if (r.ok) items = (await r.json()).items; } catch { /* 이 기기 안 결과만 보여 준다 */ }
      if (my !== findSeq) return;  // 더 늦게 친 글자의 결과만
      findMore = items.filter(o => o.lat != null).map(o => { const p = toLocal(o.lat, o.lon), a = o.road || o.parcel;
        return { n: o.name ? `${o.name} · ${a}` : a, k: o.name ? "place" : "addr", x: p.x, y: p.y, out: !inMap(p.x, p.y) }; });
      paintFind(q, false);
    }, 300);
    paintFind(q, norm(q).length >= 2);
  }
  function paintFind(q, waiting) {
    const seen = new Set(findLocal.map(o => findKey(o.n)));
    findHits = findLocal.concat(findMore.filter(o => !seen.has(findKey(o.n)) && seen.add(findKey(o.n))))
      .map(o => isPick() && !o.out && !inDomain(o.x, o.y) ? { ...o, out: true } : o)  // 제보 자리는 예보하는 곳(계산 범위) 안에서만 고른다
      .sort((a, b) => !!a.out - !!b.out).slice(0, 12);
    findSel = 0;
    findList.innerHTML = "";
    if (!q) { findList.hidden = true; findIn.setAttribute("aria-expanded", false); return; }
    if (!findHits.length) {
      findList.innerHTML = `<li class="none">${waiting ? "찾는 중이에요…" : "찾는 곳이 없어요. '평리로 157', '평리동 1351', 아파트·학교·행정복지센터 이름처럼 써 보세요."}</li>`;
    }
    findHits.forEach((o, i) => {
      const li = document.createElement("li"); li.setAttribute("role", "option"); li.id = "find" + i;
      li.setAttribute("aria-selected", i === findSel);
      if (o.out) { li.className = "out"; li.setAttribute("aria-disabled", "true"); }
      li.textContent = o.n; const sp = document.createElement("span"); sp.textContent = o.out ? (inMap(o.x, o.y) ? "예보 밖" : "지도 밖") : KIND_WORD[o.k] || ""; li.appendChild(sp);
      li.onpointerdown = e => { e.preventDefault(); goFind(o); };
      findList.appendChild(li);
    });
    findList.hidden = false; findIn.setAttribute("aria-expanded", true);
  }
  // 찾기 목록을 닫는다. 아직 오지 않은 주소 찾기 결과가 뒤늦게 와서 목록을 다시 열지 않게 그 요청도 버린다.
  function closeFind() { clearTimeout(findTimer); findSeq++; findList.hidden = true; findIn.setAttribute("aria-expanded", false); }
  function goFind(o) {
    if (o.out) return;  // 지도 밖(서구·북구 하단 밖)은 보여 주기만 한다
    findIn.value = o.n; closeFind(); findIn.blur();
    if (o.k === "zone" && !isPick()) {  // 동은 그 동만 밝게 하고 동 전체가 보이게 날아간다(제보 화면에서는 동 가운데에 핀을 꽂는다)
      onZone(o.id);
    } else onPoint(o.x, o.y);
  }
  findIn.addEventListener("input", renderFind);
  findIn.addEventListener("focus", () => { loadAddr(); if (findIn.value.trim()) renderFind(); });
  findIn.addEventListener("blur", closeFind);
  findIn.addEventListener("keydown", e => {
    if (e.key === "Enter" && findHits[findSel]) { e.preventDefault(); goFind(findHits[findSel]); }
    else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && findHits.length) {
      e.preventDefault(); findSel = (findSel + (e.key === "ArrowDown" ? 1 : findHits.length - 1)) % findHits.length;
      findList.querySelectorAll("li").forEach((li, i) => li.setAttribute("aria-selected", i === findSel));
      findIn.setAttribute("aria-activedescendant", "find" + findSel);
    } else if (e.key === "Escape") { findIn.value = ""; renderFind(); findIn.blur(); }
  });
  for (const t of ["pointerdown", "wheel", "keydown"]) findIn.parentElement.addEventListener(t, e => e.stopPropagation());
  return { reset: () => { findIdx = null; } };  // 자료가 늦게 왔을 때 찾기 목록을 다시 만든다
}

// 제보 내역(screens/myreports.html)과 신고 자료 미리보기(screens/report-doc.html).
// resident.js 보다 먼저 불러온다. S, D, F, WORD, DIR, HOME, zoneName, esc, modal, $ 는 resident.js 에 있다.
//
// 기록은 서버(/api/me/reports)에서 받는다. resident.js 가 로그인을 확인하면 S.mine 에 채운다.
// 개인정보 규칙: 주소·좌표는 담지 않고 동, 시각, 냄새, 세기만 둔다.
// 신고 자료 규칙: 사업장 이름과 의심 구역은 넣지 않는다. 숨길이 대신 신고하지 않는다.
const DOC_KEY = "sumgil-doc";         // 신고 자료로 고른 기록 id
const MY_PERIODS = [[7, "최근 7일"], [30, "최근 30일"], [90, "최근 90일"], [0, "전체"]];   // 0: 기간 없이 서버가 주는 최근 기록 전부(최근 50건)
const MY = { days: 30, sel: null, news: null, filter: "all" };
// 상태로 거르기. 취소한 제보는 '전체'에 넣지 않고 '취소'에서만 본다
const MY_FILTERS = [["all", "전체"], ["on", "지도에 반영"], ["wait", "확인 중"], ["off", "반영 안 됨"], ["canceled", "취소"]];
const myGroup = r => { const s = myGet(r).state; return s === "on" ? "on" : s === "canceled" ? "canceled" : s === "off" || s === "few" ? "off" : "wait"; };
const myIn = (r, f) => f === "all" ? r.status !== "canceled" : myGroup(r) === f;

const PG = window.SUMGIL_PROGRESS;   // 진행 단계와 서버 API(progress.js)
const myList = () => (S.mine || []).map(r => ({ ...r, id: r.key, rid: r.id })).sort((a, b) => b.at - a.at);   // 화면의 고르기(체크 칸)는 글자 id 를, 서버에는 번호(rid)를 쓴다
const myLive = rows => rows.filter(r => r.status !== "canceled");   // 취소한 제보는 목록에만 보이고 요약·지도·신고 자료에는 넣지 않는다
const MY_REFLECT_MS = 2 * 3600e3;   // 반영한 예보가 지도에 남아 있는 시간(서버 backend/odor_reports.py 의 AHEAD 와 같다)
const MY_CANCEL = ["pending", "held", "filtered"];   // 취소할 수 있는 상태(서버 규칙과 같다)

/* ---------- 진행 단계: 접수 → 숨길 확인 → 지도에 반영 ----------
   3명이 모이면 코드가 바로 반영하고, 내용이 이상하면 숨길(관리자)이 보류해 두고 확인한다(progress.js). */
// 단계 칸의 모양: 끝난 단계 done, 지금 기다리는 단계 now, 나머지 later. 반영하지 않기로 한 묶음은 기다리는 단계가 없다
const MY_STEPS = PG.STEPS, myLabel = PG.label, myGet = r => PG.mineState(r);
const myCls = (st, i) => i <= st.step ? "done" : i === st.step + 1 && !["few", "off", "canceled"].includes(st.state) ? "now" : "later";
const myWait = st => st.state === "wait" ? `${PG.MIN}명을 기다려요` : "확인하고 있어요";
// 가로 단계(제보 완료 화면): 원과 선, 단계마다 시각
function mySteps(r) {
  const st = myGet(r);
  return `<div class="pgsteps">${MY_STEPS.map((n, i) => { const c = myCls(st, i);
    return `<div class="pgst ${c}"><i>${c === "done" ? "✓" : ""}</i><b>${n}</b><small>${c === "done" ? PG.stamp(st.times[i]) : c === "now" ? myWait(st) : "-"}</small></div>`; }).join("")}</div>
    <p class="pgsay ${st.state}">${PG.say(st)}</p>`;
}
// 목록 줄: 점 4개와 지금 상태
function myChip(r) {
  const st = myGet(r), s = st.step;
  return `<span class="pgdots" aria-hidden="true">${MY_STEPS.map((_, i) => `<i class="${i <= s ? "on" : ""}"></i>`).join("")}</span><span class="pgchip ${st.state === "on" ? "end" : ["wait", "few", "off", "canceled"].includes(st.state) ? "wait" : st.state === "hold" ? "hold" : ""}">${myLabel(st)}</span>`;
}
// 상세 창: 세로 기록. 단계마다 시각과 한 줄 설명, 반영하지 않았으면 숨길이 고른 이유
function myTimeline(r) {
  const st = myGet(r);
  const done = ["제보가 저장됐어요.", st.state === "off" ? "숨길이 내용을 확인했어요." : st.auto ? `${PG.MIN}명 이상이 모여 바로 확인됐어요.` : "숨길이 내용을 확인했어요.", "3D 지도와 예보에 반영됐어요."];
  return `<ol class="pgtl">${MY_STEPS.map((n, i) => { const c = myCls(st, i);
    return `<li class="${c}"><i>${c === "done" ? "✓" : ""}</i><b>${n}</b>${c === "done" ? `<time>${PG.stamp(st.times[i])}</time>` : ""}
      ${c === "done" ? `<p>${done[i]}</p>` : c === "now" ? `<p>${myWait(st)}</p>` : ""}</li>`; }).join("")}</ol>
    <p class="pgsay ${st.state}">${PG.say(st)}</p>
    ${st.memo ? `<p class="pgmemo"><small>숨길이 남긴 말</small>${esc(st.memo)}</p>` : ""}`;
}

const myParts = ms => { const k = new Date(ms + 9 * 3600e3); return { y: k.getUTCFullYear(), mo: k.getUTCMonth() + 1, d: k.getUTCDate(), w: "일월화수목금토"[k.getUTCDay()], h: k.getUTCHours(), mi: k.getUTCMinutes() }; };
const p2 = n => String(n).padStart(2, "0");
const myWhen = ms => { const p = myParts(ms); return `${p2(p.mo)}/${p2(p.d)} (${p.w}) ${p2(p.h)}:${p2(p.mi)}`; };
const myTime = ms => { const p = myParts(ms); return `${p2(p.h)}:${p2(p.mi)}`; };
const myDayKey = ms => { const p = myParts(ms); return `${p.y}-${p.mo}-${p.d}`; };
const myDayName = ms => { const k = myDayKey(ms); return k === myDayKey(Date.now()) ? "오늘" : k === myDayKey(Date.now() - 864e5) ? "어제" : (p => `${p2(p.mo)}/${p2(p.d)} (${p.w})`)(myParts(ms)); };
const myFull = ms => { const p = myParts(ms); return `${p.y}-${p2(p.mo)}-${p2(p.d)} ${p2(p.h)}:${p2(p.mi)}`; };
const myWind = r => r.wind || "자료 없음";
const myGu = zid => zid.startsWith("27230") ? "북구" : "서구";
const myBadge = v => !v ? `<span class="muted">예보 없음</span>` : `<span class="lvbadge" style="background:${F[v]};color:${v >= 4 ? "#fff" : "#1f2328"}">${v}단계 · ${WORD[v]}</span>`;
const PLACE_TXT = { out: "실외", in: "실내 유입" };
function myCompare(r) {
  const me = r.level, fc = r.lv == null ? null : Math.max(r.lv, 1);
  const say = !me ? "세기를 고르지 않은 제보라 비교할 수 없어요." : fc == null ? "그때 예보 자료가 없어 비교할 수 없어요."
    : me > fc ? "예보보다 강하게 느꼈어요." : me < fc ? "예보보다 약하게 느꼈어요." : "예보와 비슷하게 느꼈어요.";
  return `<div class="mycmp"><div><small>내가 느낀 세기</small>${me ? myBadge(me) : `<span class="muted">자료 없음</span>`}</div>
    <span class="mycmpvs" aria-hidden="true">vs</span>
    <div><small>그때 ${esc(zoneName(r.zone))} 예보 <span class="muted">예측</span></small>${myBadge(r.lv)}</div>
    <p>${say}</p></div>`;
}

// 로그인 전·확인 중
function myNeed(el, title) {
  el.classList.add("need");
  el.innerHTML = `<div class="card mycard myneed"><h1>${title}</h1>
    <p class="muted">${S.checking ? "로그인을 확인하고 있어요…" : "제보 내역과 신고 자료는 로그인해야 볼 수 있어요."}</p>
    ${S.checking ? "" : `<div class="btnrow"><button class="cta" data-act="login">로그인 · 회원가입</button><button class="sub-btn" data-act="toMap">예보로 가기</button></div>`}</div>`;
}

// 고른 기록이 있는 동을 칠한 작은 지도(동 단위). 단계 색이 아니라 고른 동만 표시한다
// 기록이 있는 동을 그린다. 고른 기록이 있는 동은 진하게, 기록만 있는 동은 테두리만. 동을 누르면 그 동 기록을 한꺼번에 고르거나 푼다
function myMap(all, picked) {
  // 기록이 있는 구만 그린다(서구 27170, 북구 27230). 보통 한 구라 지금 크기 그대로이고, 두 구에 다 기록이 있을 때만 함께 그린다
  const gu = id => id.slice(0, 5), grps = new Set(all.map(gu));
  if (!grps.size) grps.add(gu(HOME.zone || "27170"));
  const zs = D.zones.filter(z => z.poly && grps.has(gu(z.id)));
  const pts = zs.flatMap(z => [...z.poly, ...(z.more || []).flat()]), xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);  // more: 강·산단에 잘려 떨어진 나머지 덩어리
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys), pad = 60;
  const ring = r => "M" + r.map(([x, y]) => `${x - x0 + pad},${y1 - y + pad}`).join("L") + "Z";
  const cnt = (arr, id) => arr.filter(z => z === id).length;
  const has = zs.filter(z => cnt(all, z.id));
  return `<svg class="mymap" viewBox="0 0 ${x1 - x0 + pad * 2} ${y1 - y0 + pad * 2}" preserveAspectRatio="xMidYMid meet" role="group" aria-label="기록이 있는 동. 누르면 그 동 기록을 고르거나 풀어요">
    ${zs.map(z => { const n = cnt(all, z.id), p = cnt(picked, z.id);
      return `<path class="${p ? "on" : n ? "has" : ""}" ${n ? `data-mz="${z.id}" tabindex="0" role="button" aria-pressed="${p === n}"` : ""} fill-rule="evenodd" d="${[z.poly, ...(z.holes || []), ...(z.more || [])].map(ring).join("")}"><title>${z.name}${n ? ` ${p}/${n}건 골랐어요` : ""}</title></path>`; }).join("")}
    ${has.map(z => { const [lx, ly] = z.labelAt || z.poly[0], fs = (x1 - x0) / 24;
      return `<text x="${lx - x0 + pad}" y="${y1 - ly + pad}" text-anchor="middle" style="font-size:${fs}px;stroke-width:${fs / 4}px">${z.name} ${cnt(picked, z.id)}/${cnt(all, z.id)}</text>`; }).join("")}</svg>`;
}

function renderMine() {
  const el = $("my");
  if (!el) return;
  if (!S.logged) return myNeed(el, "제보 내역");
  if (!S.mine) { el.innerHTML = `<div class="card mycard"><p class="muted">내 제보를 불러오고 있어요…</p></div>`; return; }
  el.classList.remove("need");
  const since = MY.days ? Date.now() - MY.days * 864e5 : 0;
  const all = myList().filter(r => r.at >= since), live = myLive(all);
  if (!MY.sel) MY.sel = new Set();  // 신고 자료에 넣을 기록은 처음에는 비워 두고 주민이 고른다
  // 마지막으로 본 뒤 단계가 바뀐 기록은 이 화면을 보는 동안 "새 소식"으로 표시하고, 본 것으로 남긴다
  if (!MY.news) MY.news = new Set();
  PG.news(all).forEach(k => MY.news.add(k)); PG.markSeen(all); S.news = 0;
  const picked = live.filter(r => MY.sel.has(r.id));
  const count = f => all.filter(r => myIn(r, f)).length;
  if (MY.filter !== "all" && !count(MY.filter)) MY.filter = "all";
  const list = all.filter(r => myIn(r, MY.filter));
  // 요약: 가장 많이 제보한 3시간 구간과 냄새, 그리고 지도에 반영된 건수
  const byH = Array(24).fill(0); live.forEach(r => byH[myParts(r.at).h]++);
  let best = 0, bh = 0;
  for (let h = 0; h < 24; h++) { const s = byH[h] + byH[(h + 1) % 24] + byH[(h + 2) % 24]; if (s > best) { best = s; bh = h; } }
  const kinds = {}; live.forEach(r => kinds[r.kind] = (kinds[r.kind] || 0) + 1);
  const topKind = Object.entries(kinds).sort((a, b) => b[1] - a[1])[0];
  const onN = count("on");
  const shownLive = list.filter(r => r.status !== "canceled"), allOn = shownLive.length && shownLive.every(r => MY.sel.has(r.id));
  // 날짜별로 묶는다(최근 날짜가 위)
  const days = []; list.forEach(r => { const k = myDayKey(r.at), d = days[days.length - 1]; if (d && d.k === k) d.rows.push(r); else days.push({ k, rows: [r] }); });
  const row = r => `<li class="myrow ${r.status === "canceled" ? "canceled" : MY.sel.has(r.id) ? "on" : ""}">
        <label class="mychk"><input type="checkbox" data-id="${r.id}" ${r.status === "canceled" ? "disabled" : MY.sel.has(r.id) ? "checked" : ""} aria-label="${myWhen(r.at)} 기록 신고 자료에 넣기"></label>
        <button class="myopen" data-open="${r.id}" aria-label="${myWhen(r.at)} ${esc(r.kind)} 자세히 보기"><span class="mymain"><span class="mytop"><b class="num">${myTime(r.at)}</b><small>${esc(zoneName(r.zone))} · ${PLACE_TXT[r.place] || "실외"}</small>${Date.now() - r.created < 3600e3 ? `<em class="mynew">방금 제보</em>` : ""}${MY.news.has(r.key) ? `<em class="pgnew">새 소식</em>` : ""}</span>
          <span class="mykind">${esc(r.kind)} · ${esc(r.power)}</span></span>
        <span class="myside">${myChip(r)}${myBadge(r.lv)}${CHEV}</span></button></li>`;
  const empty = !all.length ? `<div class="card mycard myempty"><p>${MY.days ? "이 기간에는 제보가 없어요." : "아직 제보가 없어요."} 냄새가 나면 바로 알려 주세요.</p><a class="cta" href="/screens/report.html">악취 제보하기</a></div>`
    : !list.length ? `<p class="muted">이 상태의 제보가 없어요.</p>` : "";
  const hidden = MY.filter === "all" ? count("canceled") : 0;

  el.innerHTML = `
    <div class="mycol">
      <section class="card mycard">
        <div class="myhead">
          <div><h1>제보 내역</h1><p class="muted">내가 제보한 냄새가 날짜별로 모여 있어요. 골라서 신고 자료를 만들 수 있어요.</p></div>
          <div class="mytools">
            <select id="myDays" aria-label="기간">${MY_PERIODS.map(([d, t]) => `<option value="${d}" ${d === MY.days ? "selected" : ""}>${t}</option>`).join("")}</select>
            <button class="sub-btn" id="myAll" ${shownLive.length ? "" : "disabled"}>${allOn ? "선택 풀기" : "모두 고르기"}</button>
          </div>
        </div>
        ${live.length ? `<p class="mysum"><b>총 ${live.length}건 제보</b><b class="myon">그중 ${onN}건 지도에 반영</b><span>주요 시간대 ${p2(bh)}:00~${p2((bh + 3) % 24)}:00 · ${esc(topKind[0])} ${topKind[1]}건</span></p>` : ""}
        ${all.length ? `<div class="myfilter" role="group" aria-label="상태로 거르기">${MY_FILTERS.filter(([f]) => f === "all" || count(f)).map(([f, t]) => `<button class="chip" data-f="${f}" aria-pressed="${MY.filter === f}">${t} <span>${count(f)}</span></button>`).join("")}</div>` : ""}
      </section>
      ${days.map(d => `<section class="myday"><h2 class="mydayh">${myDayName(d.rows[0].at)} <span>${d.rows.length}건</span></h2><ol class="mylist">${d.rows.map(row).join("")}</ol></section>`).join("")}
      ${empty}
      ${hidden ? `<p class="muted mycap">취소한 제보 ${hidden}건은 '취소'에서 볼 수 있어요.</p>` : ""}
    </div>
    <aside class="myaside">
      <section class="card mycard">
        <h3>고른 기록 위치 <span class="muted">동 단위</span></h3>
        ${myMap(live.map(r => r.zone), picked.map(r => r.zone))}
        <p class="muted mycap">동을 누르면 그 동 기록을 한꺼번에 고르거나 풀어요. 기록 하나씩은 목록의 네모 칸으로 골라요. 위치는 동까지만 보여 줘요.</p>
      </section>
      <section class="card mycard">
        <h3>신고 자료 만들기 <span class="mycnt">${picked.length}건 선택됨</span></h3>
        <p class="muted">고른 기록의 시각·냄새·바람을 한 장으로 정리해요.<br>구청에 신고할 때 첨부해 주세요.</p>
        <button class="cta mygo" id="myGo" ${picked.length ? "" : "disabled"}>${picked.length ? `선택 ${picked.length}건 · 신고 자료 만들기` : "기록을 골라 주세요"}</button>
        <p class="muted mycap">숨길이 대신 신고하지 않아요.</p>
      </section>
    </aside>`;
  $("myDays").onchange = e => { MY.days = +e.target.value; renderMine(); };
  $("myAll").onclick = () => { shownLive.forEach(r => allOn ? MY.sel.delete(r.id) : MY.sel.add(r.id)); renderMine(); };
  el.querySelectorAll("[data-f]").forEach(b => b.onclick = () => { MY.filter = b.dataset.f; renderMine(); });
  el.querySelectorAll("[data-id]").forEach(c => c.onchange = () => { c.checked ? MY.sel.add(c.dataset.id) : MY.sel.delete(c.dataset.id); renderMine(); });
  el.querySelectorAll("[data-open]").forEach(b => b.onclick = () => myOpen(all.find(r => r.id === b.dataset.open), b));
  // 지도의 동: 그 동 기록이 다 골라져 있으면 풀고, 아니면 다 고른다
  el.querySelectorAll("[data-mz]").forEach(pz => { const flip = () => { const ids = live.filter(r => r.zone === pz.dataset.mz).map(r => r.id), every = ids.every(id => MY.sel.has(id));
    ids.forEach(id => every ? MY.sel.delete(id) : MY.sel.add(id)); renderMine(); };
    pz.onclick = flip; pz.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); flip(); } }; });
  $("myGo").onclick = () => myDoc(picked.map(r => r.id), live.length);
}
function myDoc(ids, total) {
  sessionStorage.setItem(DOC_KEY, JSON.stringify({ ids, days: MY.days, total }));
  location.href = "/screens/report-doc.html";
}

// 기록 하나 자세히 보기: 제보 내역 위에 잠깐 뜨는 창
const CHEV = `<svg class="mychev" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>`;
function myOpen(r, from) {
  if (!r) return;
  let dlg = $("myDlg");
  if (!dlg) { dlg = document.createElement("div"); dlg.id = "myDlg"; dlg.className = "mydlg"; document.body.appendChild(dlg); }
  // 옛 법정동 번호(2026-12-13 전 제보)는 지금 지도에 없는 동이라 그 동 예보로 보내지 않는다
  const nowZone = D.zones.some(z => z.id === r.zone);
  const zn = zoneName(r.zone), on = MY.sel.has(r.id), n = r.people ?? 1, pst = myGet(r), met = pst.state === "on", off = r.status === "canceled";
  // 반영하면 그 동 예보를 2시간 뒤까지만 올린다(서버 AHEAD). 그 뒤에는 지금 지도에 흔적이 없어 '반영했었어요'로 바꾼다
  const metAt = r.handledAt || r.created, live = met && Date.now() - metAt < MY_REFLECT_MS;
  dlg.innerHTML = `<div class="mybox" role="dialog" aria-modal="true" aria-labelledby="myDlgT">
    <header class="mydh">
      <div><p class="muted">${Date.now() - r.created < 3600e3 ? `<em class="mynew">방금 제보</em>` : "내 제보"}</p>
        <h2 id="myDlgT">${myWhen(r.at)} · ${esc(zn)}</h2></div>
      <button class="myx" data-d="close" aria-label="닫기">×</button>
    </header>
    <div class="tiles">
      <div class="tile"><small>냄새 종류</small><b>${esc(r.kind)}</b></div>
      <div class="tile"><small>느낀 곳</small><b>${PLACE_TXT[r.place] || "실외"}</b></div>
      <div class="tile"><small>제보 위치</small><b>${myGu(r.zone)} ${esc(zn)}</b></div>
      <div class="tile"><small>그때 바람</small><b>${myWind(r)}</b><span class="muted">기상청 예보 바람</span></div>
    </div>
    ${myCompare(r)}
    <div class="myreflect ${live ? "met" : ""}">
      <div><b>${live ? "지도에 반영했어요" : met ? "지도에 반영했었어요" : off ? "취소한 제보예요" : pst.state === "hold" ? "숨길이 확인하고 있어요" : "예보는 그대로였어요"}</b>
      <span>${off ? "사람 수에 넣지 않아요." : met && !live ? `${myWhen(metAt)}에 반영했어요. 반영은 2시간쯤 이어져서 지금 지도에는 보이지 않아요.` : PG.say(pst)}${met || off ? "" : " 같은 동에서 30분 안에 서로 다른 3명이 모이면 예보를 고쳐요."}</span></div>
      ${met ? `<a ${live ? "" : 'class="ghost" '}href="/?dong=${encodeURIComponent(r.zone)}">${live ? "지도에서 보기" : "지금 지도 보기"}</a>` : "" /* 첫 화면 3D 지도의 그 동으로 간다 */}
    </div>
    ${r.memo ? `<div class="mymemo"><small>내 메모 · 나와 숨길 관리자만 봐요</small><p>${esc(r.memo)}</p></div>` : ""}
    <h3 class="pgh">진행 기록</h3>
    ${myTimeline(r)}
    <p class="muted mycap">위치는 동과 약 100m 단위로만 남겨요. 제보는 숨길이 받아서 확인해요.</p>
    <footer class="mydf">
      ${MY_CANCEL.includes(r.status) ? `<button class="mylink mycancel" data-d="cancel">제보 취소</button>` : ""}
      ${off ? "" : `<button class="mylink" data-d="pick">${on ? "신고 자료에서 빼기" : "신고 자료에 넣기"}</button>`}
      ${off ? "" : `<button class="mylink" data-d="doc">이 기록으로 신고 자료 만들기</button>`}
      <button class="cta" data-d="fc">${nowZone ? `${esc(zn)} 예보 보기` : "지도 보기"}</button>
    </footer></div>`;
  dlg.classList.add("on");
  const close = () => { dlg.classList.remove("on"); removeEventListener("keydown", esc_); from && from.focus(); };
  const esc_ = e => { if (e.key === "Escape" && !document.querySelector("dialog[open]")) close(); };
  addEventListener("keydown", esc_);
  dlg.onclick = e => { if (e.target === dlg) close(); };
  dlg.querySelector("[data-d=close]").onclick = close;
  const set = (d, f) => { const b = dlg.querySelector(`[data-d=${d}]`); if (b) b.onclick = f; };
  set("cancel", async e => { if (await myAsk()) { e.target.disabled = true; await myCancel(r); close(); renderMine(); } });
  set("pick", () => { on ? MY.sel.delete(r.id) : MY.sel.add(r.id); close(); renderMine(); });
  dlg.querySelector("[data-d=fc]").onclick = () => { location.href = nowZone ? `/?dong=${r.zone}` : "/"; };
  set("doc", () => myDoc([r.id], myLive(myList()).filter(x => !MY.days || x.at >= Date.now() - MY.days * 864e5).length));
  dlg.querySelector("[data-d=close]").focus();
}

// "취소할까요?" 확인 창. 취소하면 true. Esc 로 닫으면 취소하지 않는다
function myAsk() {
  const d = document.createElement("dialog");
  d.className = "myask"; d.setAttribute("aria-labelledby", "myAskT");
  d.innerHTML = `<form method="dialog"><h3 id="myAskT">제보를 취소할까요?</h3><p class="muted">취소하면 사람 수에서 빠지고, 되돌릴 수 없어요.</p>
    <div class="btnrow"><button class="sub-btn" value="no" autofocus>아니요</button><button class="cta" value="yes">네, 취소할게요</button></div></form>`;
  document.body.appendChild(d); d.showModal();
  return new Promise(ok => { d.onclose = () => { d.remove(); ok(d.returnValue === "yes"); }; });
}
async function myCancel(r) {
  try {
    await PG.cancel(S.token, r.rid);
    const m = S.mine.find(x => x.id === r.rid); if (m) m.status = "canceled";
    toast("제보를 취소했어요");
  } catch (e) { toast(e.name === "TimeoutError" ? "서버 응답이 늦어요. 잠시 뒤 다시 해 주세요." : e.message); refreshMine(); }  // 그새 처리됐을 수 있어 다시 받는다
}

function renderDoc() {
  const el = $("doc");
  if (!el) return;
  if (!S.logged) return myNeed(el, "신고 자료");
  if (!S.mine) { el.innerHTML = `<div class="card mycard"><p class="muted">내 제보를 불러오고 있어요…</p></div>`; return; }
  let pick = null;
  try { pick = JSON.parse(sessionStorage.getItem(DOC_KEY) || "null"); } catch { }
  const all = myLive(myList()), rows = pick ? all.filter(r => pick.ids.includes(r.id)).sort((a, b) => b.at - a.at) : [];
  const back = `<a class="myback" href="/screens/myreports.html">← 제보 내역으로 돌아가기</a>`;
  if (!rows.length) {
    el.innerHTML = `${back}<div class="card mycard docpaper"><h1>고른 기록이 없어요</h1><p class="muted">제보 내역에서 기록을 골라 신고 자료를 만들어 주세요.</p></div>`;
    return;
  }
  const gus = [...new Set(rows.map(r => myGu(r.zone)))], dongs = [...new Set(rows.map(r => zoneName(r.zone)))];
  const office = gus.length === 1 ? `${gus[0]}청` : "구청";
  const area = `대구광역시 ${gus.join("·")} ${dongs.join(", ")}`;
  const period = `${pick.days === 0 ? "전체 기간" : MY_PERIODS.find(p => p[0] === pick.days)?.[1] || "최근"} (전체 ${pick.total}건 중 ${rows.length}건)`;
  const srcTxt = () => "기상청 예보 바람(제보할 때 그 동 예보)";
  el.innerHTML = `${back}
    <article class="card mycard docpaper" id="docPaper">
      <header class="dochead">
        <div><h1>${office} 악취 민원 첨부용 신고 자료</h1>
        <p class="docmeta">대상 지역: ${esc(area)} · 기간: ${esc(period)}</p></div>
      </header>
      <table class="doctable">
        <thead><tr><th>제보 시각</th><th>동</th><th>냄새 종류</th><th>세기</th><th>느낀 곳</th><th>그때 바람</th><th>바람 출처</th></tr></thead>
        <tbody>${rows.map(r => `<tr><td class="num">${myFull(r.at)}</td><td><b>${esc(zoneName(r.zone))}</b></td><td>${esc(r.kind)}</td><td>${esc(r.power)}</td><td>${PLACE_TXT[r.place] || "실외"}</td>
          <td>${myWind(r)}</td><td class="docsrc">${srcTxt(r)}</td></tr>`).join("")}</tbody>
      </table>
      <p class="docnote">이 자료는 주민이 직접 느낀 냄새를 적은 기록이에요. 위치는 동까지만 적었고, 특정 사업장을 지목하지 않아요.</p>
      <footer class="docact">
        <button class="sub-btn" id="docCopy">복사하기</button>
        <button class="cta" id="docPdf">PDF로 저장</button>
      </footer>
    </article>
    <p class="muted doctail">숨길이 대신 신고하지 않아요. 이 자료로 ${office}에 직접 신고해 주세요.</p>`;
  $("docCopy").onclick = async () => {
    const text = [`${office} 악취 민원 첨부용 신고 자료`, `대상 지역: ${area}`, `기간: ${period}`, "",
      ...rows.map(r => `${myFull(r.at)} | ${zoneName(r.zone)} | ${r.kind} | ${r.power} | ${PLACE_TXT[r.place] || "실외"} | ${myWind(r)} | ${srcTxt(r)}`),
      "", "주민이 직접 느낀 냄새를 적은 기록이에요. 위치는 동까지만 적었어요."].join("\n");
    try { await navigator.clipboard.writeText(text); toast("신고 자료를 복사했어요"); }
    catch { toast("복사하지 못했어요. 표를 직접 선택해 복사해 주세요"); }
  };
  $("docPdf").onclick = () => window.print();   // 인쇄 창에서 "PDF로 저장"을 고른다
}


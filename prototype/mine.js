// 내 제보 내역(screens/myreports.html)과 신고 자료 미리보기(screens/report-doc.html).
// resident.js 보다 먼저 불러온다. S, D, F, WORD, DIR, HOME, zoneName, esc, modal, $ 는 resident.js 에 있다.
//
// 지금은 가상 기록이다(progress.js 의 표). 내 제보를 돌려주는 API가 아직 없다.
// 이 탭에서 방금 한 제보(report.html)는 sessionStorage 에 동 단위로만 남겨 맨 위에 더한다.
// 개인정보 규칙: 주소·좌표는 담지 않고 동, 시각, 냄새, 세기만 둔다.
// 신고 자료 규칙: 사업장 이름과 의심 구역은 넣지 않는다. 숨길이 대신 신고하지 않는다.
const MY_KEY = "sumgil-my-reports";   // 이 탭에서 한 제보(동 단위)
const DOC_KEY = "sumgil-doc";         // 신고 자료로 고른 기록 id
const MY_PERIODS = [[7, "최근 7일"], [30, "최근 30일"], [90, "최근 90일"]];
const MY = { days: 30, sel: null, news: null };

const PG = window.SUMGIL_PROGRESS;   // 진행 단계(progress.js). 가상 기록도 거기에 있어 관리자 화면과 같은 묶음을 본다
function myList() {
  const fake = PG.virtual().filter(r => r.mine && D.zones.some(z => z.id === r.zone)).map(r => ({ ...r, src: "가상" }));
  let mine = [];
  try { mine = JSON.parse(sessionStorage.getItem(MY_KEY) || "[]"); } catch { /* 없으면 가상 기록만 */ }
  return [...mine, ...fake].sort((a, b) => b.at - a.at);
}
// report.html 에서 제보를 마치면 부른다(동 단위만 남긴다. 메모는 이 탭 안에서 나만 본다). 남긴 기록을 돌려준다
function mySave(r) {
  let list = [];
  try { list = JSON.parse(sessionStorage.getItem(MY_KEY) || "[]"); } catch { }
  const i = nowIdx(), t = S.timeline[i], kind = r.kind === "기타" && r.other ? r.other : r.kind, n = people(r.zone);
  const ws = t.ws ?? (t.obs && t.obs.ws) ?? t.speed;
  const rec = { id: `s${Date.now()}`, at: r.at, zone: r.zone, kind, power: r.power, place: r.place,
    dir: t.dir, ws, lv: lvl(r.zone, i), people: n, memo: r.memo || "", src: S.live ? "실측" : "시험판",
    key: PG.feed(r.zone, kind, r.at, n, lvl(r.zone, i), r.kind === "기타", t.dir, ws) };   // 관리자 화면이 볼 묶음(동·냄새·시각·사람 수). 냄새를 직접 적었으면 보류된다
  list.push(rec);
  sessionStorage.setItem(MY_KEY, JSON.stringify(list.slice(-50)));
  return rec;
}

/* ---------- 진행 단계: 접수 → 숨길 확인 → 지도에 반영 ----------
   3명이 모이면 코드가 바로 반영하고, 내용이 이상하면 숨길(관리자)이 보류해 두고 확인한다(progress.js). */
// 단계 칸의 모양: 끝난 단계 done, 지금 기다리는 단계 now, 나머지 later. 반영하지 않기로 한 묶음은 기다리는 단계가 없다
const MY_STEPS = PG.STEPS, myLabel = PG.label;
const myCls = (st, i) => i <= st.step ? "done" : i === st.step + 1 && !["few", "off"].includes(st.state) ? "now" : "later";
const myWait = st => st.state === "wait" ? `${PG.MIN}명을 기다려요` : "확인하고 있어요";
// 가로 단계(제보 완료 화면): 원과 선, 단계마다 시각
function mySteps(r) {
  const st = PG.get(r);
  return `<div class="pgsteps">${MY_STEPS.map((n, i) => { const c = myCls(st, i);
    return `<div class="pgst ${c}"><i>${c === "done" ? "✓" : ""}</i><b>${n}</b><small>${c === "done" ? PG.stamp(st.times[i]) : c === "now" ? myWait(st) : "-"}</small></div>`; }).join("")}</div>
    <p class="pgsay ${st.state}">${PG.say(st)}</p>`;
}
// 목록 줄: 점 4개와 지금 상태
function myChip(r) {
  const st = PG.get(r), s = st.step;
  return `<span class="pgdots" aria-hidden="true">${MY_STEPS.map((_, i) => `<i class="${i <= s ? "on" : ""}"></i>`).join("")}</span><span class="pgchip ${st.state === "on" ? "end" : ["wait", "few", "off"].includes(st.state) ? "wait" : st.state === "hold" ? "hold" : ""}">${myLabel(st)}</span>`;
}
// 상세 창: 세로 기록. 단계마다 시각과 한 줄 설명, 반영하지 않았으면 숨길이 고른 이유
function myTimeline(r) {
  const st = PG.get(r);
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
const myFull = ms => { const p = myParts(ms); return `${p.y}-${p2(p.mo)}-${p2(p.d)} ${p2(p.h)}:${p2(p.mi)}`; };
const myWind = r => `${DIR[r.dir]}풍 ${Number(r.ws).toFixed(1)}m/s`;
const myGu = zid => zid.startsWith("27230") ? "북구" : "서구";
const myBadge = v => `<span class="lvbadge" style="background:${F[v]};color:${v >= 4 ? "#fff" : "#1f2328"}">${v}단계 · ${WORD[v]}</span>`;
const PLACE_TXT = { out: "실외", in: "실내 유입" };

// 로그인 전·확인 중
function myNeed(el, title) {
  el.classList.add("need");
  el.innerHTML = `<div class="card mycard myneed"><h1>${title}</h1>
    <p class="muted">${S.checking ? "로그인을 확인하고 있어요…" : "내 제보 내역과 신고 자료는 로그인해야 볼 수 있어요."}</p>
    ${S.checking ? "" : `<div class="btnrow"><button class="cta" data-act="login">로그인 · 회원가입</button><button class="sub-btn" data-act="toMap">예보로 가기</button></div>`}</div>`;
}

// 고른 기록이 있는 동을 칠한 작은 지도(동 단위). 단계 색이 아니라 고른 동만 표시한다
function myMap(zones) {
  const grp = (zones[0] || HOME.zone).startsWith("27230") ? "27230" : "27170";
  const zs = D.zones.filter(z => z.poly && z.id.startsWith(grp));
  const pts = zs.flatMap(z => z.poly), xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys), pad = 60;
  const ring = r => "M" + r.map(([x, y]) => `${x - x0 + pad},${y1 - y + pad}`).join("L") + "Z";
  const cnt = id => zones.filter(z => z === id).length;
  const on = zs.filter(z => cnt(z.id));
  return `<svg class="mymap" viewBox="0 0 ${x1 - x0 + pad * 2} ${y1 - y0 + pad * 2}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="고른 기록이 있는 동">
    ${zs.map(z => `<path class="${cnt(z.id) ? "on" : ""}" fill-rule="evenodd" d="${ring(z.poly)}${(z.holes || []).map(ring).join("")}"><title>${z.name}${cnt(z.id) ? ` ${cnt(z.id)}건` : ""}</title></path>`).join("")}
    ${on.map(z => { const [lx, ly] = z.labelAt || z.poly[0], fs = (x1 - x0) / 24;
      return `<text x="${lx - x0 + pad}" y="${y1 - ly + pad}" text-anchor="middle" style="font-size:${fs}px;stroke-width:${fs / 4}px">${z.name} ${cnt(z.id)}건</text>`; }).join("")}</svg>`;
}

function renderMine() {
  const el = $("my");
  if (!el) return;
  if (!S.logged) return myNeed(el, "내 제보 내역");
  el.classList.remove("need");
  const since = Date.now() - MY.days * 864e5;
  const list = myList().filter(r => r.at >= since);
  if (!MY.sel) MY.sel = new Set(list.map(r => r.id));
  // 마지막으로 본 뒤 단계가 바뀐 기록은 이 화면을 보는 동안 "새 소식"으로 표시하고, 본 것으로 남긴다
  if (!MY.news) MY.news = new Set();
  PG.news().forEach(k => MY.news.add(k)); PG.markSeen();
  const picked = list.filter(r => MY.sel.has(r.id));
  // 요약: 가장 많이 제보한 3시간 구간과 냄새
  const byH = Array(24).fill(0); list.forEach(r => byH[myParts(r.at).h]++);
  let best = 0, bh = 0;
  for (let h = 0; h < 24; h++) { const s = byH[h] + byH[(h + 1) % 24] + byH[(h + 2) % 24]; if (s > best) { best = s; bh = h; } }
  const kinds = {}; list.forEach(r => kinds[r.kind] = (kinds[r.kind] || 0) + 1);
  const topKind = Object.entries(kinds).sort((a, b) => b[1] - a[1])[0];
  const allOn = list.length && picked.length === list.length;

  el.innerHTML = `
    <div class="mycol">
      <section class="card mycard">
        <div class="myhead">
          <div><h1>내 제보 내역 <span class="vtag">가상 기록 포함</span></h1><p class="muted">내가 제보한 냄새가 모여 있어요. 골라서 신고 자료를 만들 수 있어요.</p></div>
          <div class="mytools">
            <select id="myDays" aria-label="기간">${MY_PERIODS.map(([d, t]) => `<option value="${d}" ${d === MY.days ? "selected" : ""}>${t}</option>`).join("")}</select>
            <button class="sub-btn" id="myAll" ${list.length ? "" : "disabled"}>${allOn ? "선택 풀기" : "전체 선택"}</button>
          </div>
        </div>
        <p class="mysum">${list.length ? `<b>총 ${list.length}건 제보</b><span>주요 시간대 ${p2(bh)}:00~${p2((bh + 3) % 24)}:00 · ${esc(topKind[0])} ${topKind[1]}건</span>` : `<b>이 기간에는 제보가 없어요</b>`}</p>
      </section>
      <ol class="mylist">${list.map(r => `<li class="myrow ${MY.sel.has(r.id) ? "on" : ""}">
        <label class="mychk"><input type="checkbox" data-id="${r.id}" ${MY.sel.has(r.id) ? "checked" : ""} aria-label="${myWhen(r.at)} 기록 신고 자료에 넣기"></label>
        <button class="myopen" data-open="${r.id}" aria-label="${myWhen(r.at)} ${esc(r.kind)} 자세히 보기"><span class="mymain"><span class="mytop"><b class="num">${myWhen(r.at)}</b><small>${esc(zoneName(r.zone))} · ${PLACE_TXT[r.place] || "실외"}</small>${r.virtual ? `<span class="vtag">가상</span>` : `<em class="mynew">방금 제보</em>`}${MY.news.has(r.key) ? `<em class="pgnew">새 소식</em>` : ""}</span>
          <span class="mykind">${esc(r.kind)} · ${esc(r.power)}</span></span>
        <span class="myside">${myChip(r)}${myBadge(r.lv)}${CHEV}</span></button></li>`).join("")}</ol>
      ${list.length ? "" : `<p class="muted">기간을 늘려 보거나, 냄새가 나면 제보해 주세요.</p>`}
    </div>
    <aside class="myaside">
      <section class="card mycard">
        <h3>고른 기록 위치 <span class="muted">${esc(zoneName(HOME.zone))} 중심 · 동 단위</span></h3>
        ${myMap(picked.map(r => r.zone))}
        <p class="muted mycap">${picked.length ? `${[...new Set(picked.map(r => zoneName(r.zone)))].join(", ")} · ${MY_PERIODS.find(p => p[0] === MY.days)[1]}` : "기록을 고르면 동이 표시돼요."} 위치는 동까지만 보여 줘요.</p>
      </section>
      <section class="card mycard">
        <h3>신고 자료 만들기 <span class="mycnt">${picked.length}건 선택됨</span></h3>
        <p class="muted">고른 기록의 시각·냄새 종류·세기와 그때 바람을 한 장으로 정리해 드려요. 구청에 직접 신고할 때 첨부해 주세요.</p>
        <button class="cta mygo" id="myGo" ${picked.length ? "" : "disabled"}>선택 ${picked.length}건 · 신고 자료 만들기</button>
        <p class="muted mycap">숨길이 대신 신고하지 않아요.</p>
      </section>
    </aside>`;
  $("myDays").onchange = e => { MY.days = +e.target.value; MY.sel = null; renderMine(); };
  $("myAll").onclick = () => { MY.sel = new Set(allOn ? [] : list.map(r => r.id)); renderMine(); };
  el.querySelectorAll("[data-id]").forEach(c => c.onchange = () => { c.checked ? MY.sel.add(c.dataset.id) : MY.sel.delete(c.dataset.id); renderMine(); });
  el.querySelectorAll("[data-open]").forEach(b => b.onclick = () => myOpen(list.find(r => r.id === b.dataset.open), b));
  $("myGo").onclick = () => myDoc(picked.map(r => r.id), list.length);
}
function myDoc(ids, total) {
  sessionStorage.setItem(DOC_KEY, JSON.stringify({ ids, days: MY.days, total }));
  location.href = "/screens/report-doc.html";
}

// 기록 하나 자세히 보기: 내 제보 내역 위에 잠깐 뜨는 창
const CHEV = `<svg class="mychev" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>`;
function myOpen(r, from) {
  if (!r) return;
  let dlg = $("myDlg");
  if (!dlg) { dlg = document.createElement("div"); dlg.id = "myDlg"; dlg.className = "mydlg"; document.body.appendChild(dlg); }
  const zn = zoneName(r.zone), on = MY.sel.has(r.id), n = r.people ?? 1, pst = PG.get(r), met = pst.state === "on";
  const src = r.src === "실측" ? "기상청 서구 관측소 실측" : r.src === "시험판" ? "기상청 서구 관측소(지난 기록)" : "가상 값";
  dlg.innerHTML = `<div class="mybox" role="dialog" aria-modal="true" aria-labelledby="myDlgT">
    <header class="mydh">
      <div><p class="muted">${r.virtual ? `<span class="vtag">가상 기록</span>` : `<em class="mynew">방금 제보</em>`}</p>
        <h2 id="myDlgT">${myWhen(r.at)} · ${esc(zn)}</h2></div>
      <button class="myx" data-d="close" aria-label="닫기">×</button>
    </header>
    <div class="tiles">
      <div class="tile"><small>냄새 종류</small><b>${esc(r.kind)}</b></div>
      <div class="tile"><small>세기</small><b>${esc(r.power)}</b></div>
      <div class="tile"><small>느낀 곳</small><b>${PLACE_TXT[r.place] || "실외"}</b></div>
      <div class="tile"><small>제보 위치</small><b>${myGu(r.zone)} ${esc(zn)}</b></div>
      <div class="tile"><small>그때 바람</small><b>${myWind(r)}</b><span class="muted">${src}</span></div>
      <div class="tile"><small>그때 ${esc(zn)} 예보</small><b>${myBadge(r.lv)}</b><span class="muted">예측</span></div>
    </div>
    <div class="myreflect ${met ? "met" : ""}">
      <div><b>${met ? "지도에 반영했어요" : pst.state === "hold" ? "숨길이 확인하고 있어요" : "예보는 그대로였어요"}</b>
      <span>${met ? `${esc(zn)}에서 30분 안에 주민 ${n}명이 제보해 예측을 고쳤어요.` : `그때 ${esc(zn)}에서 30분 안에 제보한 주민 ${n}명${n >= 3 ? ". " + PG.say(pst) : ". 서로 다른 3명이 모이면 예보를 고쳐요."}`}</span></div>
      ${met ? `<a href="/?dong=${encodeURIComponent(r.zone)}">지도에서 보기</a>` : "" /* 첫 화면 3D 지도의 그 동으로 간다 */}
    </div>
    ${r.memo ? `<div class="mymemo"><small>내 메모 · 나만 봐요</small><p>${esc(r.memo)}</p></div>` : ""}
    <h3 class="pgh">진행 기록</h3>
    ${myTimeline(r)}
    <p class="muted mycap">위치는 동까지만 남겨요. 제보는 숨길이 받아서 확인해요.</p>
    <footer class="mydf">
      <button class="sub-btn" data-d="pick">${on ? "신고 자료에서 빼기" : "신고 자료에 넣기"}</button>
      <button class="sub-btn" data-d="fc">${esc(zn)} 예보 보기</button>
      <button class="cta" data-d="doc">이 기록으로 신고 자료 만들기</button>
    </footer></div>`;
  dlg.classList.add("on");
  const close = () => { dlg.classList.remove("on"); removeEventListener("keydown", esc_); from && from.focus(); };
  const esc_ = e => { if (e.key === "Escape") close(); };
  addEventListener("keydown", esc_);
  dlg.onclick = e => { if (e.target === dlg) close(); };
  dlg.querySelector("[data-d=close]").onclick = close;
  dlg.querySelector("[data-d=pick]").onclick = () => { on ? MY.sel.delete(r.id) : MY.sel.add(r.id); close(); renderMine(); };
  dlg.querySelector("[data-d=fc]").onclick = () => { location.href = `/?dong=${r.zone}`; };
  dlg.querySelector("[data-d=doc]").onclick = () => myDoc([r.id], myList().filter(x => x.at >= Date.now() - MY.days * 864e5).length);
  dlg.querySelector("[data-d=close]").focus();
}

function renderDoc() {
  const el = $("doc");
  if (!el) return;
  if (!S.logged) return myNeed(el, "신고 자료");
  let pick = null;
  try { pick = JSON.parse(sessionStorage.getItem(DOC_KEY) || "null"); } catch { }
  const all = myList(), rows = pick ? all.filter(r => pick.ids.includes(r.id)).sort((a, b) => b.at - a.at) : [];
  const back = `<a class="myback" href="/screens/myreports.html">← 내 제보 내역으로 돌아가기</a>`;
  if (!rows.length) {
    el.innerHTML = `${back}<div class="card mycard docpaper"><h1>고른 기록이 없어요</h1><p class="muted">내 제보 내역에서 기록을 골라 신고 자료를 만들어 주세요.</p></div>`;
    return;
  }
  const gus = [...new Set(rows.map(r => myGu(r.zone)))], dongs = [...new Set(rows.map(r => zoneName(r.zone)))];
  const office = gus.length === 1 ? `${gus[0]}청` : "구청";
  const area = `대구광역시 ${gus.join("·")} ${dongs.join(", ")}`;
  const period = `${MY_PERIODS.find(p => p[0] === pick.days)?.[1] || "최근"} (전체 ${pick.total}건 중 ${rows.length}건)`;
  const anyVirtual = rows.some(r => r.virtual);
  const srcTxt = r => r.src === "실측" ? "기상청 서구 관측소" : r.src === "시험판" ? "기상청 서구 관측소(지난 기록)" : "가상 값";
  el.innerHTML = `${back}
    <article class="card mycard docpaper" id="docPaper">
      <header class="dochead">
        <div><h1>${office} 악취 민원 첨부용 신고 자료</h1>
        <p class="docmeta">대상 지역: ${esc(area)} · 기간: ${esc(period)}</p></div>
        ${anyVirtual ? `<span class="vtag">가상</span>` : ""}
      </header>
      <table class="doctable">
        <thead><tr><th>제보 시각</th><th>동</th><th>냄새 종류</th><th>세기</th><th>느낀 곳</th><th>그때 바람</th><th>바람 출처</th></tr></thead>
        <tbody>${rows.map(r => `<tr><td class="num">${myFull(r.at)}</td><td><b>${esc(zoneName(r.zone))}</b></td><td>${esc(r.kind)}</td><td>${esc(r.power)}</td><td>${PLACE_TXT[r.place] || "실외"}</td>
          <td>${myWind(r)} <span class="vtag">${r.src}</span></td><td class="docsrc">${srcTxt(r)}</td></tr>`).join("")}</tbody>
      </table>
      <p class="docnote">이 자료는 주민이 직접 느낀 냄새를 적은 기록이에요. 위치는 동까지만 적었고, 특정 사업장을 지목하지 않아요.${anyVirtual ? " 가상 표시가 붙은 줄은 화면 시험용 가상 기록이에요." : ""}</p>
      <footer class="docact">
        <button class="sub-btn" id="docCopy">복사하기</button>
        <button class="cta" id="docPdf">PDF로 저장</button>
      </footer>
    </article>
    <p class="muted doctail">숨길이 대신 신고하지 않아요. 이 자료로 ${office}에 직접 신고해 주세요.</p>`;
  $("docCopy").onclick = async () => {
    const text = [`${office} 악취 민원 첨부용 신고 자료`, `대상 지역: ${area}`, `기간: ${period}`, "",
      ...rows.map(r => `${myFull(r.at)} | ${zoneName(r.zone)} | ${r.kind} | ${r.power} | ${PLACE_TXT[r.place] || "실외"} | ${myWind(r)} (${r.src}) | ${srcTxt(r)}`),
      "", "주민이 직접 느낀 냄새를 적은 기록이에요. 위치는 동까지만 적었어요."].join("\n");
    try { await navigator.clipboard.writeText(text); toast("신고 자료를 복사했어요"); }
    catch { toast("복사하지 못했어요. 표를 직접 선택해 복사해 주세요"); }
  };
  $("docPdf").onclick = () => window.print();   // 인쇄 창에서 "PDF로 저장"을 고른다
}

// 관리자 화면이나 구청 화면(다른 탭)에서 단계가 바뀌면 내 제보 내역을 바로 다시 그린다
addEventListener("storage", e => { if (e.key === PG.KEY && S.view === "mine" && S.logged && !document.querySelector(".mydlg.on")) renderMine(); });

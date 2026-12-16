// 제보 내역(screens/myreports.html)과 민원 첨부 자료(screens/report-doc.html).
// resident.js 보다 먼저 불러온다. S, D, F, WORD, DIR, HOME, zoneName, esc, modal, $ 는 resident.js 에 있다.
//
// 기록은 서버(/api/me/reports)에서 받는다. resident.js 가 로그인을 확인하면 S.mine 에 채운다.
// 개인정보 규칙: 주소·좌표는 담지 않고 동, 시각, 냄새, 세기만 둔다.
// 민원 첨부 자료 규칙: 사업장 이름과 의심 구역은 넣지 않는다. 숨길이 대신 신고하지 않는다.
const DOC_KEY = "sumgil-doc";         // 민원 첨부 자료로 고른 기록 id
const MY_PERIODS = [[7, "최근 7일"], [30, "최근 30일"], [90, "최근 90일"], [0, "전체"]];   // 0: 기간 없이 서버가 주는 최근 기록 전부(최근 50건)
// 새로고침이면 처음부터(고르기 끔, 체크 없음). 첨부 자료 화면에서 뒤로 가기나 '← 제보 내역으로'로 왔을 때만 고른 기록을 되살린다
const MY_RELOAD = (performance.getEntriesByType?.("navigation")[0] || {}).type === "reload";
const MY = { days: 30, sel: null, news: null, filter: "all", zone: "", pick: !MY_RELOAD && new URLSearchParams(location.search).has("pick") };  // pick: 민원 첨부 자료에 넣을 기록을 고르는 중(체크 칸이 보인다)
// 상태로 거르기. '전체'에는 취소한 제보도 넣고, 취소한 제보는 체크할 수 없어 민원 첨부 자료에는 들어가지 않는다
const MY_FILTERS = [["all", "전체"], ["wait", "대기 중"], ["on", "반영됨"], ["off", "반영 안 됨"], ["canceled", "취소"]];  // 결과가 아직 바뀔 수 있는 대기 중을 앞에, 직접 취소한 제보는 맨 뒤에
const myGroup = r => { const s = myGet(r).state; return s === "on" ? "on" : s === "canceled" ? "canceled" : s === "off" || s === "few" ? "off" : "wait"; };
const myIn = (r, f) => f === "all" || myGroup(r) === f;  // 전체에는 취소한 제보도 넣어 칸 숫자의 합과 맞춘다

const PG = window.SUMGIL_PROGRESS;   // 진행 단계와 서버 API(progress.js)
const myList = () => (S.mine || []).map(r => ({ ...r, id: r.key, rid: r.id })).sort((a, b) => b.at - a.at);   // 화면의 고르기(체크 칸)는 글자 id 를, 서버에는 번호(rid)를 쓴다
const myLive = rows => rows.filter(r => r.status !== "canceled");   // 취소한 제보는 목록에만 보이고 요약·지도·민원 첨부 자료에는 넣지 않는다
const MY_REFLECT_MS = 2 * 3600e3;   // 반영한 예보가 지도에 남아 있는 시간(서버 backend/odor_reports.py 의 AHEAD 와 같다)
const MY_CANCEL = ["pending", "held", "filtered"];   // 취소할 수 있는 상태(서버 규칙과 같다)

/* ---------- 진행 단계: 접수 → AI 확인 → 관리자 확인 → 지도에 반영 ----------
   AI가 믿을 만하다고 본 제보는 관리자를 거치지 않고 코드가 바로 반영하고, 내용이 이상하면 관리자가 보류해 두고 확인한다(progress.js). */
// 단계 칸의 모양: 끝난 단계 done, 자동 반영이라 건너뛴 관리자 확인 skip, 지금 기다리는 단계 now, 나머지 later. 반영하지 않기로 한 묶음은 기다리는 단계가 없다
const MY_STEPS = PG.STEPS, myLabel = PG.label, myGet = r => PG.mineState(r);
const myCls = (st, i) => {
  if (st.skip && i === PG.ADMIN) return "skip";
  if (i <= st.step) return "done";
  return i === (st.next ?? st.step + 1) && !["few", "off", "canceled"].includes(st.state) ? "now" : "later";
};
const myWait = (st, i) => i === PG.ADMIN ? "확인 중" : "기다리는 중";
// 가로 단계(제보 완료 화면): 원과 선, 단계마다 시각
function mySteps(r) {
  const st = myGet(r);
  return `<div class="pgsteps">${MY_STEPS.map((n, i) => { const c = myCls(st, i);
    return `<div class="pgst ${c}"><i>${c === "done" ? "✓" : c === "skip" ? "→" : ""}</i><b>${n}</b><small>${c === "done" ? PG.stamp(st.times[i]) : c === "skip" ? "자동 반영" : c === "now" ? myWait(st, i) : "-"}</small></div>`; }).join("")}</div>
    <p class="pgsay ${st.state}">${PG.say(st)}</p>`;
}
// 목록 줄: 지금 상태 하나만 색 점과 글자로(예보 비교는 상세 창에서 본다)
const MY_ROW = { wait: "대기 중", hold: "대기 중", few: "인원 미달", on: "반영됨", off: "반영 제외", canceled: "취소함" };
function myChip(r) {
  const st = myGet(r);
  return `<span class="myst ${st.state}"><i aria-hidden="true"></i>${MY_ROW[st.state] || myLabel(st)}</span>`;
}
// 관리자가 반영하지 않은 이유의 종류(서버 reports.reason_code, backend/report_check.py REASONS). 서버는 관리자가 반영하지 않은 제보에만 준다
const MY_WHY = {
  below_need: "30분 안에 같은 동 이웃 3명이 모이지 않아 반영하지 않았어요.",
  data_mismatch: "그 시각 바람 방향이나 센서 값과 맞지 않아 반영하지 않았어요.",
  duplicate: "앞서 보낸 제보와 겹쳐 반영하지 않았어요.",
  unrelated: "악취와 관계없는 내용이라 반영하지 않았어요.",
  other: "내용을 확인할 수 없어 반영하지 않았어요.",
};
// 상세 창: 지금 상태 제목과 쉬운 설명 한 줄(상태마다 하나만 말한다)
function myStatus(r) {
  const st = myGet(r), at = r.handledAt || r.created, live = Date.now() - at < MY_REFLECT_MS;
  const [t, say] = {
    wait: ["이웃 제보를 기다리고 있어요", "30분 안에 같은 동 이웃 3명이 모이면 바로 반영돼요."],
    few: ["예보에는 반영되지 않았어요", "30분 안에 같은 동 이웃 3명의 제보가 모이지 않았어요."],
    hold: ["관리자가 확인하고 있어요", ""],
    on: live ? ["예보에 반영됐어요", "이 제보로 그 동 예보가 올라갔어요. 2시간쯤 이어져요."]
      : ["예보에 반영됐었어요", `${myWhen(at)}에 반영했어요. 2시간이 지나 지금 예보에는 없어요.`],
    off: ["예보에는 반영하지 않았어요", MY_WHY[r.reasonCode] || "관리자가 확인한 뒤 반영하지 않기로 했어요."],
    canceled: ["취소한 제보예요", "제보한 사람 수에 넣지 않아요."],
  }[st.state] || ["", ""];
  return { st, t, say, met: st.state === "on" && live };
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
const PLACE_TXT = { out: "실외", in: "실내 유입" };   // 민원 첨부 자료(문서)용 말
// 내가 맡은 세기와 제보 당시 예보를 크게 나란히. 숫자는 지도와 같은 1~5단계
// 냄새 눈금 하나에 '나'(내가 맡은 세기)와 '예보'(제보 당시 예측)를 찍어 얼마나 떨어져 있는지 보여 준다
function myCompare(r) {
  const me = r.level || null, fc = r.lv == null ? null : Math.max(r.lv, 1);
  const say = !me ? "세기를 고르지 않아 비교할 수 없어요" : fc == null ? "제보 당시 예보 자료가 없어요"
    : me > fc ? "예보보다 냄새가 더 났어요" : me < fc ? "예보보다 냄새가 덜 났어요" : "예보와 비슷했어요";
  const tag = (v, cls, t, pos) => `<em class="mdtag ${cls}" style="left:${pos}%">${t}</em>`;
  const seg = v => {
    const both = me === v && fc === v;
    return `<div class="mdseg">${fc === v ? tag(v, "fc", "예보", both ? 30 : 50) : ""}${me === v ? tag(v, "me", "나", both ? 70 : 50) : ""}
      <span style="background:${F[v]}"></span><small>${v === 1 ? "거의 없음" : WORD[v]}</small></div>`;
  };
  return `<div class="mdcmp"><h3>${say}</h3><div class="mdbar">${[1, 2, 3, 4, 5].map(seg).join("")}</div>
    <p>'예보'는 제보한 때의 예측이에요. 제보가 모이면 예보를 고쳐요.</p></div>`;
}

// 로그인 전·확인 중
function myNeed(el, title) {
  el.classList.add("need");
  el.innerHTML = `<div class="card mycard myneed"><h1>${title}</h1>
    <p class="muted">${S.checking ? "로그인을 확인하고 있어요…" : "제보 내역과 민원 첨부 자료는 로그인해야 볼 수 있어요."}</p>
    ${S.checking ? "" : `<div class="btnrow"><button class="cta" data-act="login">로그인 · 회원가입</button><button class="sub-btn" data-act="toMap">예보로 가기</button></div>`}</div>`;
}

// 고른 기록이 있는 동을 칠한 작은 지도(동 단위). 단계 색이 아니라 고른 동만 표시한다
// 기록이 있는 동을 그린다. 고른 기록이 있는 동은 진하게, 기록만 있는 동은 테두리만. 동을 누르면 그 동 기록을 한꺼번에 고르거나 푼다
// 동·기간 고르기: 휴대전화 기본 선택창 대신 알림 설정의 시각 칸과 같은 목록(.alpick·.alhgrid)이 칸 아래에 뜬다. items: [값, 글, 묶음 이름]
const mySelect = (id, label, items, cur) => {
  const now = items.find(([v]) => v === cur) || items[0];
  return `<span class="alsel"><button type="button" class="alpick" id="${id}" aria-label="${label}: ${esc(now[1])}" aria-haspopup="listbox" aria-expanded="false">${esc(now[1])}</button><div class="alhgrid" role="listbox" aria-label="${label}" hidden>${items.map(([v, t, g], i) =>
    `${g && g !== (items[i - 1] || [])[2] ? `<p>${g}</p>` : ""}<button type="button" role="option" data-v="${v}" class="${v === now[0] ? "on" : ""}" aria-selected="${v === now[0]}">${esc(t)}</button>`).join("")}</div></span>`;
};
function mySelectClose(but) { document.querySelectorAll(".mytools .alhgrid").forEach(b => { if (b !== but) { b.hidden = true; b.previousElementSibling.setAttribute("aria-expanded", "false"); } }); }
function mySelectBind(id, pick) {
  const btn = $(id); if (!btn) return;
  const box = btn.nextElementSibling, opts = [...box.querySelectorAll("button")];
  btn.onclick = () => { mySelectClose(box); box.hidden = !box.hidden; btn.setAttribute("aria-expanded", !box.hidden); if (!box.hidden) box.querySelector(".on").focus({ preventScroll: true }); };
  box.onclick = e => { const b = e.target.closest("[data-v]"); if (b) { pick(b.dataset.v); $(id)?.focus(); } };
  box.onkeydown = e => { const k = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (e.key === "Escape") { mySelectClose(); btn.focus(); }
    else if (k) { e.preventDefault(); opts[(opts.indexOf(document.activeElement) + k + opts.length) % opts.length].focus(); } };
}
document.addEventListener("click", e => { if (!e.target.closest(".mytools .alsel")) mySelectClose(); });
function renderMine() {
  const el = $("my");
  if (!el) return;
  if (!S.logged) return myNeed(el, "제보 내역");
  if (!S.mine) { el.classList.add("need"); el.innerHTML = `<div class="card mycard"><p class="muted">내 제보를 불러오고 있어요…</p></div>`; return; }
  el.classList.remove("need");
  const since = MY.days ? Date.now() - MY.days * 864e5 : 0;
  const all = myList().filter(r => r.at >= since), live = myLive(all);
  // 체크 칸은 「민원 첨부 자료 만들기」를 눌러야 나온다. 넣을 기록은 처음에는 비워 두고 주민이 고른다. 첨부 자료 화면에서 '← 제보 내역으로'로 돌아오면
  // 그때 고른 기록(DOC_KEY)과 기간을 되살려 한두 건만 빼거나 더할 수 있게 한다
  if (!MY.sel) { if (MY_RELOAD) myPickUrl(); const p = MY_RELOAD ? null : myPick(); MY.sel = new Set(p ? p.ids : []); if (p && p.days != null) MY.days = p.days; }
  // 마지막으로 본 뒤 단계가 바뀐 기록은 이 화면을 보는 동안 "새 소식"으로 표시하고, 본 것으로 남긴다
  if (!MY.news) MY.news = new Set();
  PG.news(all).forEach(k => MY.news.add(k)); PG.markSeen(all); S.news = 0;
  const picked = live.filter(r => MY.sel.has(r.id));
  // 동 거르기: 고른 동의 기록만 보여 준다(고르기는 목록 체크에서만 한다)
  const zcnt = {}; live.forEach(r => zcnt[r.zone] = (zcnt[r.zone] || 0) + 1);
  if (MY.zone && !all.some(r => r.zone === MY.zone)) MY.zone = "";
  const inZone = all.filter(r => !MY.zone || r.zone === MY.zone);
  const count = f => inZone.filter(r => myIn(r, f)).length;
  if (MY.filter !== "all" && !count(MY.filter)) MY.filter = "all";
  const list = inZone.filter(r => myIn(r, MY.filter));
  // 동 고르기 칸: 이 기간에 제보한 예보 동만 구별로 묶어 보인다(옛 동 번호 제보는 '모든 동'에서만 보인다)
  const zoneItems = [["", "모든 동"], ...GRPS.flatMap(([p, g]) => D.zones.filter(d => d.id.startsWith(p) && zcnt[d.id]).map(d => [d.id, `${zoneName(d.id)} (${zcnt[d.id]})`, g]))];
  const shownLive = list.filter(r => r.status !== "canceled"), allOn = shownLive.length && shownLive.every(r => MY.sel.has(r.id));
  // 날짜별로 묶는다(최근 날짜가 위)
  const days = []; list.forEach(r => { const k = myDayKey(r.at), d = days[days.length - 1]; if (d && d.k === k) d.rows.push(r); else days.push({ k, rows: [r] }); });
  // 한 줄 = 표 한 행: 체크 · 시각 · 동·장소 · 냄새·세기 · 상태
  const row = r => `<li class="myrow ${r.status === "canceled" ? "canceled" : (MY.pick && MY.sel.has(r.id)) ? "on" : ""}">
        ${MY.pick ? `<label class="mychk"><input type="checkbox" data-id="${r.id}" ${r.status === "canceled" ? "disabled" : MY.sel.has(r.id) ? "checked" : ""} aria-label="${myWhen(r.at)} 기록 첨부 자료에 넣기"></label>` : ""}
        <button class="myopen" data-open="${r.id}" aria-label="${myWhen(r.at)} ${esc(r.kind)} 자세히 보기">
          <b class="mytime num">${myTime(r.at)}</b>
          <span class="myplace"><b>${esc(zoneName(r.zone))}</b><small>${PLACE_TXT[r.place] || "실외"}</small></span>
          <span class="mykind">${r.level ? `<i class="mylv" style="background:${F[r.level]};color:${r.level >= 4 ? "#fff" : "#1f2328"}" title="${r.level}단계 ${WORD[r.level]}">${r.level}</i>` : ""}<b>${esc(r.kind).replace(/ 냄새$/, "<span> 냄새</span>")}</b>${Date.now() - r.created < 3600e3 ? `<em class="mynew">방금 제보</em>` : ""}</span>
          <span class="myside">${myChip(r)}${CHEV}</span></button></li>`;
  const empty = !all.length && S.mineErr ? `<div class="card mycard myempty"><p>제보 내역을 불러오지 못했어요. 잠시 뒤 다시 보여 드려요.</p></div>`
    : !all.length ? `<div class="card mycard myempty"><p>${MY.days ? "이 기간에는 제보가 없어요." : "아직 제보가 없어요."} 냄새가 나면 바로 알려 주세요.</p><a class="cta" href="/screens/report.html">악취 제보하기</a></div>`
    : !list.length ? `<p class="muted">이 상태의 제보가 없어요.</p>` : "";


  el.innerHTML = `
    <div class="mycol">
      <div class="myhead"><h1>제보 내역</h1>${live.length ? `<button type="button" class="mymake" id="myMake" aria-pressed="${MY.pick}">${MY.pick ? "고르기 취소" : `${DOC_ICON}민원 첨부 자료 만들기`}</button>` : ""}</div>
      <div class="mybar">
        ${all.length ? `<div class="myfilter" role="group" aria-label="상태로 거르기">${MY_FILTERS.filter(([f]) => f === "all" || count(f)).map(([f, t]) => `<button class="mytab" data-f="${f}" aria-pressed="${MY.filter === f}">${t} <span>${count(f)}</span></button>`).join("")}</div>` : "<span></span>"}
        <div class="mytools">
          ${all.length ? mySelect("myZone", "동", zoneItems, MY.zone) : ""}
          ${mySelect("myDays", "기간", MY_PERIODS, MY.days)}
          <button class="sub-btn" id="myAll" ${shownLive.length ? "" : "disabled"}>${allOn ? "선택 풀기" : "모두 고르기"}</button>
        </div>
        ${MY.pick ? `<div class="mypick" role="region" aria-label="민원 첨부 자료 만들기"><span>${picked.length ? `<b>${picked.length}건</b> 골랐어요` : "자료에 넣을 제보를 체크해 주세요"}</span>
          <button class="cta mygo" id="myGo" ${picked.length ? "" : "disabled"}>자료 만들기</button></div>` : ""}
      </div>
      ${days.map(d => `<section class="myday"><h2 class="mydayh">${myDayName(d.rows[0].at)} <span>${d.rows.length}건</span></h2><ol class="mylist">${d.rows.map(row).join("")}</ol></section>`).join("")}
      ${empty}
    </div>`;
  mySelectBind("myDays", v => { MY.days = +v; renderMine(); });
  if ($("myMake")) $("myMake").onclick = () => { MY.pick = !MY.pick; if (!MY.pick) MY.sel.clear(); myPickUrl(); renderMine(); };
  $("myAll").onclick = () => { MY.pick = true; myPickUrl(); shownLive.forEach(r => allOn ? MY.sel.delete(r.id) : MY.sel.add(r.id)); renderMine(); };
  el.querySelectorAll("[data-f]").forEach(b => b.onclick = () => { MY.filter = b.dataset.f; renderMine(); });
  el.querySelectorAll("[data-id]").forEach(c => c.onchange = () => { c.checked ? MY.sel.add(c.dataset.id) : MY.sel.delete(c.dataset.id); renderMine(); });
  el.querySelectorAll("[data-open]").forEach(b => b.onclick = () => {
    const r = all.find(x => x.id === b.dataset.open);
    if (!MY.pick || r.status === "canceled") return myOpen(r, b);
    MY.sel.has(r.id) ? MY.sel.delete(r.id) : MY.sel.add(r.id); renderMine();  // 고르는 중에는 줄을 눌러도 체크된다
  });
  mySelectBind("myZone", v => { MY.zone = v; renderMine(); });
  if ($("myGo")) $("myGo").onclick = () => myDoc(picked.map(r => r.id), live.length);
}
const DOC_ICON = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6M12 12v6M9 15h6"/></svg>`;
function myPick() { try { const p = JSON.parse(sessionStorage.getItem(DOC_KEY) || "null"); return p && Array.isArray(p.ids) ? p : null; } catch { return null; } }
// 고르는 중인지를 주소(?pick)에 남긴다. 첨부 자료 화면에서 브라우저 뒤로 가기로 돌아와도 체크 칸이 다시 보인다
// (주소에 없으면 고른 줄은 파랗게 남는데 체크 칸만 사라졌다)
function myPickUrl() { const u = new URL(location.href); MY.pick ? u.searchParams.set("pick", "") : u.searchParams.delete("pick"); history.replaceState(history.state, "", u.pathname + u.search.replace("pick=", "pick") + u.hash); }
function myDoc(ids, total) {
  sessionStorage.setItem(DOC_KEY, JSON.stringify({ ids, days: MY.days, total }));
  myPickUrl();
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
  const zn = zoneName(r.zone), n = r.people ?? 1, off = r.status === "canceled";
  const ms = myStatus(r);
  dlg.innerHTML = `<div class="mybox" role="dialog" aria-modal="true" aria-labelledby="myDlgT">
    <header class="mydh">
      <div><p class="muted">${Date.now() - r.created < 3600e3 ? `<em class="mynew">방금 제보</em>` : "내 제보"}</p>
        <h2 id="myDlgT">${myWhen(r.at)} · ${myGu(r.zone)} ${esc(zn)}</h2></div>
      <button class="myx" data-d="close" aria-label="닫기">×</button>
    </header>
    ${myCompare(r)}
    <div class="mdfacts">
      <div><small>냄새 종류</small><b>${esc(r.kind)}</b></div>
      <div><small>느낀 곳</small><b>${PLACE_TXT[r.place] || "실외"}</b></div>
      <div><small>제보 당시 풍향·풍속</small><b>${myWind(r)}</b></div>
    </div>
    <section class="mdstat ${ms.met ? "met" : ""}">
      ${mySteps(r).replace(/<p class="pgsay[^]*$/, "")}
      <div class="mdst-h"><b>${ms.t}</b>
        ${ms.met ? `<a href="${nowZone ? `/?dong=${encodeURIComponent(r.zone)}` : "/"}">지도에서 보기</a>` : "" /* 반영이 이어지는 동안만. 첫 화면 3D 지도의 그 동으로 간다 */}</div>
      ${ms.say ? `<p>${ms.say}</p>` : ""}
      ${ms.st.memo ? `<p class="mdnote"><small>관리자가 남긴 말</small>${esc(ms.st.memo)}</p>` : ""}</section>
    ${r.memo ? `<p class="mdmemo"><small>내 메모 · 나와 숨길 관리자만 봐요</small>${esc(r.memo)}</p>` : ""}
    <footer class="mydf">
      ${MY_CANCEL.includes(r.status) ? `<button class="mylink mycancel" data-d="cancel">제보 취소</button>` : ""}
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
  dlg.querySelector("[data-d=fc]").onclick = () => { location.href = nowZone ? `/?dong=${r.zone}` : "/"; };
  dlg.querySelector("[data-d=close]").focus();
}

// "취소할까요?" 확인 창. 취소하면 true. Esc 로 닫으면 취소하지 않는다
function myAsk() {
  const d = document.createElement("dialog");
  d.className = "myask askc"; d.setAttribute("aria-labelledby", "myAskT");
  d.innerHTML = `<form method="dialog"><h3 id="myAskT">제보를 취소할까요?</h3><p>취소한 제보는 되돌릴 수 없어요.</p>
    <div class="askc-btns"><button class="askc-no" value="no" autofocus>닫기</button><button class="askc-yes" value="yes">취소하기</button></div></form>`;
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

// 민원 첨부 자료: 왼쪽은 PDF로 저장할 기록, 오른쪽은 민원 사이트에 붙여 넣을 제목·내용. 숨길은 대신 신고하지 않는다
const ICON_OUT = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 16 16 8M9 8h7v7"/></svg>`;
const DOC_SITES = [["두드리소 열기", "대구시 민원", "https://dudeuriso.daegu.go.kr/"], ["국민신문고 열기", "", "https://www.epeople.go.kr/"]];
const docDay = ms => { const p = myParts(ms); return `${p2(p.mo)}.${p2(p.d)}(${p.w})`; };
const docTag = l => `<em class="doctag" style="color:${T[l] || "var(--sub)"};background:color-mix(in srgb, ${F[l] || "#ccc"} 22%, #fff)">${POWERS[l - 1] ? POWERS[l - 1][1] : ""}</em>`;
// 민원 글·PDF용 말. 구청은 숨길 단계 기준을 모르니 세기는 말로 쓰고, PDF에만 "(5단계 중 N)"을 붙인다
const DOC_ADV = ["", "아주 약하게", "약하게", "어느 정도", "짙게", "매우 짙게"];   // 세기 1~5 → "냄새가 짙게 났습니다"
const DOC_PLACE = { out: "밖에서", in: "집 안에서(밖에서 들어온 냄새)" };
const docSmell = k => /(냄새|내)$/.test(k) ? k : `${k} 냄새`;
const docLv = r => r.level ? `${r.power} (5단계 중 ${r.level})` : r.power || "";
function renderDoc() {
  const el = $("doc");
  if (!el) return;
  if (!S.logged) return myNeed(el, "민원 첨부 자료");
  if (!S.mine) { el.innerHTML = `<div class="card mycard"><p class="muted">내 제보를 불러오고 있어요…</p></div>`; return; }
  const pick = myPick();
  const all = myLive(myList()), rows = pick ? all.filter(r => pick.ids.includes(r.id)).sort((a, b) => b.at - a.at) : [];
  if (!rows.length) {
    el.innerHTML = `<a class="myback" href="/screens/myreports.html">← 제보 내역으로</a><div class="card mycard docpaper"><h1>고른 기록이 없어요</h1><p class="muted">제보 내역에서 기록을 골라 민원 첨부 자료를 만들어 주세요.</p></div>`;
    return;
  }
  const gus = [...new Set(rows.map(r => myGu(r.zone)))], dongs = [...new Set(rows.map(r => zoneName(r.zone)))];
  // 서구·북구 기록을 같이 고르면 처리 기관은 대구광역시(시청)로 안내하고, 글은 "대구 서구·북구"로 적는다
  const guTxt = gus.join("·"), office = gus.length === 1 ? `대구광역시 ${gus[0]}` : "대구광역시";
  const area = `대구광역시 ${guTxt} ${dongs.join(", ")}`;
  // 기간: 고른 기록의 실제 날짜 범위만 적는다(예: 2026.12.14 ~ 12.15 (2건))
  const a0 = myParts(Math.min(...rows.map(x => x.at))), a1 = myParts(Math.max(...rows.map(x => x.at)));
  const ymd = p => `${p.y}.${p2(p.mo)}.${p2(p.d)}`, sameDay = ymd(a0) === ymd(a1);
  const period = `${ymd(a0)}(${a0.w})${sameDay ? "" : ` ~ ${a1.y === a0.y ? `${p2(a1.mo)}.${p2(a1.d)}` : ymd(a1)}(${a1.w})`}`;   // 예: 2026.12.14(월) ~ 12.15(화)
  const at = ms => { const p = myParts(ms); return `${p2(p.mo)}.${p2(p.d)}(${p.w}) ${p2(p.h)}:${p2(p.mi)}`; };   // PDF 표 일시: 12.14(월) 15:03
  const p0 = myParts(Date.now()), file = `악취기록_대구${gus.join("")}_${p2(p0.mo)}${p2(p0.d)}`;
  const old = [...rows].sort((a, b) => a.at - b.at);
  const when = r => { const p = myParts(r.at); return `${p.mo}월 ${p.d}일(${p.w}) ${p.h}시 ${p.mi}분, ${zoneName(r.zone)} ${DOC_PLACE[r.place] || DOC_PLACE.out}`; };
  const line = r => `· ${when(r)} ${docSmell(r.kind)}${r.power ? `(${r.power})` : ""}`;
  const md = p => `${p.mo}월 ${p.d}일`;
  // 제목: 동은 2곳까지만 적고 나머지는 "외 N곳"
  const title = `대구 ${guTxt} ${dongs.slice(0, 2).join("·")}${dongs.length > 2 ? ` 외 ${dongs.length - 2}곳` : ""} 악취 확인 요청`;
  // 1건이면 한 문장, 여러 건이면 날짜 범위 + 목록
  const one = rows.length === 1 && rows[0];
  const who = gus.length === 1 ? `대구 ${guTxt}에 사는 주민입니다.` : "대구에 사는 주민입니다.";   // 두 구가 섞이면 "서구·북구에 사는"이 어색해 구를 빼고, 다음 문장에 적는다
  const body = (one
    ? [who, `${when(one)} ${docSmell(one.kind)}가 ${DOC_ADV[one.level] ? `${DOC_ADV[one.level]} ` : ""}났습니다.`, "",
      "기록을 첨부하니 확인해 주시고, 반복되면 원인을 살펴봐 주세요."]
    : [who, `${sameDay ? `${md(a0)}에` : `${md(a0)}부터 ${md(a1)}까지`} ${gus.length > 1 ? `${guTxt}에서 ` : ""}악취를 ${rows.length}번 기록했습니다.`, "",
      ...old.map(line), "", "기록을 첨부하니 확인해 주시고, 반복되면 원인을 살펴봐 주세요."]).join("\n");
  // 돌아가기는 제목 위 왼쪽(빈 화면과 같은 자리). ?pick: 고른 기록을 그대로 둔 채 제보 내역의 고르기 상태로 돌아간다
  el.innerHTML = `<a class="myback" href="/screens/myreports.html?pick">← 제보 내역으로</a>
    <header class="dochd"><div><h1>민원 첨부 자료</h1><p class="muted">아래 글과 파일을 민원 사이트에 그대로 옮기면 돼요.</p></div>
      <p class="dochd-r">제보 내역에서 <b class="num">${rows.length}건</b> 골랐어요</p></header>
    <div class="docgrid">
      <section class="card docfile"><h2>첨부 파일</h2><p class="docsub">기록 ${rows.length}건 · 저장해서 민원에 첨부해 주세요</p>
        <ul class="docrows">${rows.map(r => { const p = myParts(r.at); return `<li><span class="docwhen"><b>${docDay(r.at)}</b><small class="num">${p2(p.h)}:${p2(p.mi)}</small></span>
          <span class="docwhat"><b title="${esc(zoneName(r.zone))} · ${esc(r.kind)}">${esc(zoneName(r.zone))} · ${esc(r.kind)}</b><small title="${PLACE_TXT[r.place] || "실외"} · 바람 ${esc(myWind(r))}">${PLACE_TXT[r.place] || "실외"} · 바람 ${esc(myWind(r))}</small></span>${r.level ? docTag(r.level) : "<span></span>"}
          <button class="docdrop" type="button" data-drop="${r.id}" aria-label="${docDay(r.at)} ${p2(p.h)}:${p2(p.mi)} 기록 빼기" title="빼기"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button></li>`; }).join("")}</ul>
        <p class="docfoot">위치는 동까지만 적어요. 바람은 기상청 예보예요.</p>
        <button class="cta docsave" id="docPdf">PDF로 저장</button></section>
      <section class="card doctext"><h2>민원 글</h2><p class="docsub">칸마다 복사해서 민원 사이트에 붙여 넣어 주세요</p>
        <p class="doclbl">제목</p><div class="docbox doct"><b id="docTitle">${esc(title)}</b><button class="doccopy" data-copy="docTitle">복사</button></div>
        <p class="doclbl">내용</p><div class="docbox docb"><p id="docBody">${esc(body).replace(/\n/g, "<br>")}</p><button class="doccopy" data-copy="docBody">복사</button></div>
        <div class="docwhere"><p>처리 기관을 <b>${office}</b>로 골라 직접 내 주세요 · 숨길과 관계없는 사이트예요</p>
          <div class="docsites">${DOC_SITES.map(([t, s, u], i) => `<a class="docsite${i ? "" : " main"}" href="${u}" target="_blank" rel="noopener noreferrer"><b>${t}</b><small>${s}</small>${ICON_OUT}</a>`).join("")}</div></div></section>
    </div>
    <article class="docprint" aria-hidden="true"><h1>악취 발생 기록</h1>
      <table class="docinfo"><tbody>
        <tr><th>대상 지역</th><td>${esc(area)}</td></tr><tr><th>기간</th><td>${esc(period)}</td></tr>
        <tr><th>기록 수</th><td>${rows.length}건</td></tr><tr><th>작성일</th><td>${ymd(p0)}</td></tr>
        <tr><th>출처</th><td>숨길(대구 서구·북구 악취 예보)에서 주민이 남긴 기록</td></tr></tbody></table>
      <table class="doctable"><thead><tr><th>일시</th><th>동</th><th>냄새 종류</th><th>세기</th><th>느낀 곳</th><th>그때 바람</th></tr></thead>
        <tbody>${old.map(r => `<tr><td>${at(r.at)}</td><td>${esc(zoneName(r.zone))}</td><td>${esc(r.kind)}</td><td>${esc(docLv(r))}</td><td>${r.place === "in" ? "실내(밖에서 들어옴)" : "실외"}</td><td>${esc(myWind(r))}</td></tr>`).join("")}</tbody></table>
      <p class="docnote">주민이 직접 느낀 냄새를 기록한 자료입니다. 위치는 동 단위로만 적었으며, 특정 사업장을 지목하지 않습니다. 바람은 기상청 예보 값입니다.</p>
      <p class="docask"><b>요청 사항</b> 위 일시에 악취가 발생했는지 확인해 주시고, 반복될 경우 원인을 살펴봐 주시기 바랍니다.</p></article>`;
  // 기록 줄의 [빼기]: 고른 기록에서 그 한 건만 빼고 다시 그린다(제목·글·PDF 모두 다시 만든다). 제보 내역의 체크도 같이 빠진다
  el.querySelectorAll("[data-drop]").forEach(b => b.onclick = () => {
    sessionStorage.setItem(DOC_KEY, JSON.stringify({ ...pick, ids: pick.ids.filter(id => id !== b.dataset.drop) }));
    renderDoc();
  });
  const texts = { docTitle: title, docBody: body };
  el.querySelectorAll("[data-copy]").forEach(b => b.onclick = async () => {
    try {
      await navigator.clipboard.writeText(texts[b.dataset.copy]);
      b.textContent = "✓ 복사됨"; b.classList.add("done");   // 어디까지 복사했는지 단추에 남긴다
    }
    catch { toast("복사하지 못했어요. 글을 직접 선택해 복사해 주세요"); }
  });
  // 인쇄 창에서 'PDF로 저장'을 고른다. 저장 이름이 파일 이름과 같게 잠깐 제목을 바꾼다
  // 제목은 인쇄 창이 닫힌 뒤(afterprint)에 되돌린다. 사파리는 print() 가 바로 돌아와 그 전에 되돌리면 원래 제목으로 저장된다
  $("docPdf").onclick = () => {
    const t = document.title; document.title = file;
    addEventListener("afterprint", () => { document.title = t; }, { once: true });
    window.print();
  };
}


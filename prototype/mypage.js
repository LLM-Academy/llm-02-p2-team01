// 내 숨길(screens/mypage.html, 예전 이름 마이페이지). resident.js 보다 먼저 불러온다. S, HOME, sb, esc, zoneName, $ 는 resident.js 에 있다.
//
// 오른쪽 위 포인트 칩과 내 메뉴(usermenu.js)로만 들어온다(탭줄에는 두지 않는다).
// 출석은 "출석 도장 찍기" 단추로 한다(작업자 결정, 2026-12-13. BM 최종본의 "예보를 보면 출석"과 다르다).
// 출석·포인트는 서버 기능이 아직 없어서 "준비 중"으로 보여 준다. 가상 숫자를 넣지 않는다.
// 포인트 규칙의 숫자는 BM 최종본(research/1211/1211_BM모델_최종본.md 14절)의 가정값이다.
const MP_EARN = [
  ["📅", "출석 도장", "+10P"],
  ["🔥", "7일 연속 출석", "+20P"],
  ["🏆", "30일 개근", "+120P"],
  ["✅", "첫 번째 제보 반영", "+50P"],
  ["✅", "두 번째 제보 반영", "+100P"],
];
const MP_RULES = [
  "<b>이웃 3명</b>의 제보가 예보에 반영되면 포인트를 줘요.<br>혼자 제보하면 받을 수 없어요.",
  "같은 계정은 한 명으로 세요.<br>30분 안에 같은 냄새를 다시 보내면 세지 않아요.",
  "제보 보상은 하루 2건, 한 달 450P까지예요.",
  "거짓 제보로 확인되면 포인트가 취소돼요.",
  "적립한 날부터 1년 뒤 사라져요.<br>사라지기 30일 전에 알려 드려요.",
  "1,000P부터 쿠폰으로 바꿔요.<br>현금으로는 바꿀 수 없어요.",
  "다른 사람에게 넘길 수 없고, 탈퇴하면 사라져요.",
  "만 14세 미만은 포인트를 받을 수 없어요.",
];
const MP_LV = { 3: "보통(3단계) 이상", 4: "짙음(4단계) 이상", 5: "매우 짙음(5단계)만" };
// pts: 서버의 포인트·출석 자료. 아직 서버가 없어 null 이고, 그동안은 "준비 중"으로 그린다. 오면 아래 모양을 쓴다
//   { total, att, bonus, report,        모은 포인트 합계와 출석·보너스·제보로 나눈 값
//     month: { report },                이번 달 제보 보상(한 달 450P 한도)
//     streak, days: [1, 3, ...],        연속 출석 일수, 이번 달 출석한 날
//     months: { "2026-11": [2, 5, ...] }, 지난달들 출석한 날(달력 ‹ › 로 넘겨 본다)
//     expiring,                         30일 안에 사라질 포인트
//     history: [{ kind: "att"|"bonus"|"report"|"use", title, at, p }] }  at: ms, p: 받은(+)·쓴(-) 포인트
const MP = { user: null, alert: null, loading: false, pts: null, tab: "all", mon: 0, stamp: false, side: null };  // side: 오른쪽 칸 "hist"(포인트 내역) | "earn"(받는 법)
const MP_COUPON = 1000, MP_MONTH_MAX = 450;
const MP_KIND = { att: ["📅", "출석"], bonus: ["🔥", "출석"], report: ["✅", "제보"], use: ["🎟️", "사용"] };

// 이메일·가입 방법은 로그인 세션에서, 알림 단계는 알림 설정 서버(/api/me/alerts)에서 받는다
function mpLoad() {
  if (MP.loading || !S.token) return; MP.loading = true;
  sb?.auth.getUser().then(({ data }) => { MP.user = data.user || null; renderMypage(); }).catch(() => { });
  fetch("/api/me/alerts", { headers: { Authorization: `Bearer ${S.token}` } }).then(r => r.ok ? r.json() : Promise.reject())
    .then(j => { MP.alert = j.settings ? (j.settings.on === false ? "끔" : MP_LV[j.settings.lv] || MP_LV[4]) : "설정 전"; renderMypage(); })
    .catch(() => { MP.alert = "불러오지 못했어요"; renderMypage(); });
}

// 이번 달 달력(한국 시간). 출석한 날(days)을 칠하고, 연속 출석이 이어지면 받을 보너스 날을 금색으로 표시한다
function mpCalendar(days = [], streak = 0, on = false, off = 0) {
  const now = new Date(Date.now() + 9 * 3600e3), k = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - off, 1));
  const y = k.getUTCFullYear(), m = k.getUTCMonth(), today = off ? 0 : now.getUTCDate();
  if (off) on = false;  // 지난달에는 오늘 칸·보너스 날이 없다
  const first = new Date(Date.UTC(y, m, 1)).getUTCDay(), last = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
  const n7 = on && mpNext(streak, 7, days.includes(today)), n30 = on && mpNext(streak, 30, days.includes(today));
  const stamp = (d, now) => `<b>${d}</b><em class="mpstamp${now ? " big" : ""}${now && MP.stamp ? " new" : ""}" aria-label="${d}일 출석">출석</em>`;
  const cells = [...Array(first).fill('<span class="x"></span>'),
    ...Array.from({ length: last }, (_, i) => {
      const d = i + 1, done = days.includes(d);
      const gift = !done && (n30 && n30.day === d ? 120 : n7 && n7.day === d ? 20 : 0);
      if (d === today) return done ? `<span class="today stamped">${stamp(d, true)}</span>`
        : `<button class="today" data-mpcheck>${d}<i>${gift ? `🎁 +${gift}` : "출석하기"}</i></button>`;
      return done ? `<span class="stamped">${stamp(d)}</span>` : `<span class="${gift ? "next" : ""}">${d}${gift ? `<i>🎁 +${gift}</i>` : ""}</span>`;
    })];
  while (cells.length % 7) cells.push('<span class="x"></span>');
  return { title: `${y}년 ${m + 1}월`, rows: cells.length / 7, count: days.length,
    html: "일월화수목금토".split("").map(d => `<b>${d}</b>`).join("") + cells.join("") };
}

// 이번 달 내 제보(제보 내역과 같은 자료). 취소한 제보는 세지 않는다
function mpMonth() {
  const k = new Date(Date.now() + 9 * 3600e3), start = Date.UTC(k.getUTCFullYear(), k.getUTCMonth(), 1) - 9 * 3600e3;
  const rows = (S.mine || []).filter(r => r.status !== "canceled" && (r.created || r.at) >= start);
  return { n: rows.length, on: rows.filter(r => r.status === "applied").length };
}

const mpP = n => `${n.toLocaleString("ko-KR")}P`;
const mpWhen = t => { const d = new Date(t + 9 * 3600e3); return `${d.getUTCMonth() + 1}/${d.getUTCDate()} (${"일월화수목금토"[d.getUTCDay()]}) ${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}`; };
// 그 사람의 연속 출석 일수로 셈한 다음 보너스 날(한국 시간). 오늘 아직 안 찍었으면 오늘 찍는다고 보고 센다.
// left: 오늘부터 며칠 뒤(0 = 오늘), day: 이번 달 날짜(다음 달이면 0)
function mpNext(streak, every, todayDone) {
  const run = todayDone ? streak : streak + 1;   // 오늘까지 이어진 날 수
  let left = (every - run % every) % every;
  if (todayDone && left === 0) left = every;      // 오늘 이미 받았으면 다음 번
  const k = new Date(Date.now() + 9 * 3600e3), d = new Date(k.getTime() + left * 864e5);
  return { left, day: d.getUTCMonth() === k.getUTCMonth() ? d.getUTCDate() : 0,
    date: `${d.getUTCMonth() + 1}/${d.getUTCDate()}(${"일월화수목금토"[d.getUTCDay()]})` };
}

function mpHero(real, mon) {
  const mine = `<div class="mpline"><span>이번 달 내 제보</span><b class="num">${S.mine ? `${mon.n}건 · 예보에 반영 ${mon.on}건` : "불러오는 중…"}</b></div>`;
  const pt = real || { total: 0, att: 0, bonus: 0, report: 0, month: { report: 0 }, expiring: 0, history: [] };
  const left = Math.max(0, MP_COUPON - pt.total), mr = (pt.month && pt.month.report) || 0;
  return `<section class="mpcard mphero" aria-label="내 포인트">
    <div class="mprow"><b>내 포인트</b><span class="mptag${real ? " as" : ""}">${real ? (MP.preview ? "미리보기" : "가정") : "준비 중"}</span></div>
    <div class="mprow" style="align-items:flex-end">
      <div class="mpbig num">${pt.total.toLocaleString("ko-KR")}<small>P</small></div>
      <div class="mpleft">${left ? `쿠폰까지<br><b class="num">${mpP(left)}</b>` : "<b>쿠폰으로<br>바꿀 수 있어요</b>"}</div>
    </div>
    <div class="mpbar"><i style="width:${Math.min(100, pt.total / MP_COUPON * 100)}%"></i></div>
    <div class="mpsplit"><span>출석 <b class="num">${mpP(pt.att || 0)}</b></span><span>보너스 <b class="num">${mpP(pt.bonus || 0)}</b></span><span>제보 <b class="num">${mpP(pt.report || 0)}</b></span></div>
    <div class="mpline"><span>30일 안에 사라질 포인트</span><b class="num">${mpP(pt.expiring || 0)}</b></div>
    <div class="mpline"><span>이번 달 제보 보상</span><div class="mpbar sm"><i style="width:${Math.min(100, mr / MP_MONTH_MAX * 100)}%"></i></div><b class="num">${mr} / ${MP_MONTH_MAX}P</b></div>
    ${mine}
    <button class="mpbtn" ${left ? "disabled" : ""}>${left ? "1,000P부터 쿠폰으로 바꿀 수 있어요" : "쿠폰으로 바꾸기"}</button></section>`;
}

function mpHistList(pt) {
  if (!pt || !(pt.history || []).length) return `<div class="mpempty"><span aria-hidden="true">🪙</span><b>아직 포인트 내역이 없어요</b><p class="muted">${pt ? "출석하거나 제보가 예보에 반영되면 여기에 쌓여요." : "포인트가 시작되면 출석과 반영된 제보로 받은 포인트가 여기에 쌓여요."}</p></div>`;
  const tabs = [["all", "전체"], ["att", "출석"], ["report", "제보"], ["use", "사용"]];
  const rows = pt.history.filter(h => MP.tab === "all" || MP_KIND[h.kind][1] === tabs.find(t => t[0] === MP.tab)[1]);
  return `<div class="mpchips">${tabs.map(([k, w]) => `<button data-mptab="${k}" aria-pressed="${MP.tab === k}">${w}</button>`).join("")}</div>
    <ul class="mphist">${rows.length ? rows.map(h => `<li><span class="mpico" aria-hidden="true">${MP_KIND[h.kind][0]}</span><div>${esc(h.title)}<small>${mpWhen(h.at)}</small></div><b class="num ${h.p < 0 ? "minus" : ""}">${h.p > 0 ? "+" : ""}${mpP(h.p)}</b></li>`).join("") : `<li class="muted">이 종류의 내역이 없어요</li>`}</ul>
    <p class="mpnote">적립한 날부터 1년 뒤 사라지고, 30일 전에 알려 드려요.</p>`;
}
function mpEarn() {
  return `<ul class="mpearn">${MP_EARN.map(([i, t, p]) => `<li><span class="mpico" aria-hidden="true">${i}</span><b>${t}</b><em>${p}</em></li>`).join("")}</ul>
    <div class="mprules-box">
      <h3>꼭 알아 두세요</h3>
      <ul class="mprl" tabindex="0">${MP_RULES.map(t => `<li>${t}</li>`).join("")}</ul>
    </div>`;
}
// 오른쪽 칸: 포인트 내역과 받는 법을 한 칸에 두고 위 탭으로 바꾼다. 내역이 없으면 받는 법부터 보여 준다
function mpSide(pt) {
  const side = MP.side || (pt && (pt.history || []).length ? "hist" : "earn");
  return `<section class="mpcard mpside" aria-label="포인트 내역과 받는 법">
    <div class="mpseg" role="tablist">${[["hist", "포인트 내역"], ["earn", "포인트 받는 법"]].map(([k, w]) => `<button role="tab" data-mpside="${k}" aria-selected="${side === k}">${w}</button>`).join("")}${side === "earn" ? '<small>숫자는 가정</small>' : ""}</div>
    ${side === "hist" ? mpHistList(pt) : mpEarn()}</section>`;
}

// 내 정보: 계정, 우리 집, 알림. 맨 아래 작게 회원 탈퇴
function mpMe(u, kakao) {
  const row = (icon, label, value, href, act) => `<li><span class="mpico" aria-hidden="true">${icon}</span><div><small>${label}</small><b>${value}</b></div><a class="mpact" href="${href}">${act}</a></li>`;
  return `<section class="mpcard mpme" aria-label="내 정보">
    <div class="mpwho"><span class="mpav" aria-hidden="true">👤</span><div><b>${u ? esc(u.email || "이메일 없음") : "불러오는 중…"}</b><small>${u ? (kakao ? "카카오로 가입했어요" : "이메일로 가입했어요") : ""}</small></div><button class="mpout" data-mpleave>회원 탈퇴</button></div>
    <ul class="mprows">
      ${row("🏠", "우리 집", esc(HOME.addr || "") || "자료 없음", "/screens/account.html?edit", "바꾸기")}
      ${row("🔔", "냄새 알림", MP.alert || "불러오는 중…", "/screens/alerts.html", MP.alert === "설정 전" ? "켜기" : "설정")}
    </ul></section>`;
}

function mpAttend(pt) {
  const k = new Date(Date.now() + 9 * 3600e3), pm = new Date(Date.UTC(k.getUTCFullYear(), k.getUTCMonth() - MP.mon, 1));
  const key = `${pm.getUTCFullYear()}-${String(pm.getUTCMonth() + 1).padStart(2, "0")}`;
  const cal = mpCalendar(!pt ? [] : MP.mon ? (pt.months || {})[key] || [] : pt.days || [], pt ? pt.streak || 0 : 0, !!pt, MP.mon);
  const todayOk = pt && (pt.days || []).includes(new Date(Date.now() + 9 * 3600e3).getUTCDate());
  const btn = todayOk ? `<span class="mpok">✔ 오늘 출석 +10P</span>` : `<button class="mpcheck" data-mpcheck>출석 도장 찍기</button>`;
  const head = `<div class="mpstreak"><span aria-hidden="true">${pt && pt.streak ? "🔥" : "📅"}</span><div><b>${!pt ? "출석 기록을 준비하고 있어요" : pt.streak ? `${pt.streak}일 연속 출석 중` : "오늘 첫 출석을 해 보세요"}</b>
    <p class="muted">${!pt ? "시작하면 출석한 날에 도장이 찍혀요." : todayOk ? "오늘 출석 도장을 찍었어요. 내일 또 만나요" : "하루 한 번 도장을 찍으면 10P를 받아요"}</p></div>${btn}</div>`;
  const n7 = pt && mpNext(pt.streak || 0, 7, todayOk), n30 = pt && mpNext(pt.streak || 0, 30, todayOk);
  return `<section class="mpcard mpcal" aria-label="출석 체크">
    <h2>출석 체크 <span class="mpmon"><button data-mpmon="1" aria-label="이전 달">‹</button><small>${cal.title}</small><button data-mpmon="-1" aria-label="다음 달" ${MP.mon ? "" : "disabled"}>›</button></span></h2>${head}
    <div class="cal" style="grid-template-rows:auto repeat(${cal.rows},1fr)">${cal.html}</div>
    ${pt ? `<div class="mpkey"><div class="mplegend"><span><i class="ok"></i>출석한 날</span><span><i class="next"></i>보너스 받는 날</span><span class="muted">${MP.mon ? "이달" : "이번 달"} ${cal.count}번 출석</span></div>
    ${MP.mon ? "" : `<div class="mplegend"><span>🎁 7일 연속 +20P ${n7.left ? `· ${n7.date}` : "· 오늘"}</span><span>🏆 30일 개근 +120P ${n30.left ? `· ${n30.date}` : "· 오늘"}</span></div>`}</div>` : ""}</section>`;
}

// 출석 도장. 서버가 생기면 여기서 출석 API를 부르고 받은 자료로 MP.pts 를 바꾼다.
// 지금은 서버가 없어 "미리보기"(MP.preview)로 이 브라우저에만 저장한다(계정마다 따로). 날짜가 바뀌어도 쌓은 포인트는 남는다.
// 서버 자료가 아니라 이 기기에서 고칠 수 있으므로 쿠폰 교환 등 실제 혜택에는 쓰지 않는다
const MP_KEY = "sumgil-mp-preview-v1";
const mpKst = t => new Date(t + 9 * 3600e3).toISOString().slice(0, 10);
const mpStoreKey = () => `${MP_KEY}:${MP.user ? MP.user.id : "me"}`;
// 저장한 출석 날짜(dates)와 내역(history)에서 화면용 포인트 자료를 다시 만든다. 연속 출석은 어제나 오늘까지 이어진 날 수다
function mpBuild(st) {
  const dates = [...new Set(st.dates || [])].sort(), history = st.history || [], now = Date.now(), cur = mpKst(now).slice(0, 7);
  const pt = { total: 0, att: 0, bonus: 0, report: 0, month: { report: 0 }, streak: 0, days: [], months: {}, expiring: 0, history, dates };
  history.forEach(h => { pt.total += h.p; if (h.kind === "att") pt.att += h.p; else if (h.kind === "bonus") pt.bonus += h.p; });
  dates.forEach(d => { const m = d.slice(0, 7), n = Number(d.slice(8)); if (m === cur) pt.days.push(n); else (pt.months[m] = pt.months[m] || []).push(n); });
  let t = dates.includes(mpKst(now)) ? now : now - 864e5;
  while (dates.includes(mpKst(t))) { pt.streak++; t -= 864e5; }
  return pt;
}
function mpRestore() {
  if (MP.pts || !MP.user) return;
  let st = null; try { st = JSON.parse(localStorage.getItem(mpStoreKey()) || "null"); } catch { /* 저장을 못 읽으면 빈 상태로 */ }
  if (st && (st.dates || []).length) { MP.pts = mpBuild(st); MP.preview = true; }
}
function mpSave(pt) { try { localStorage.setItem(mpStoreKey(), JSON.stringify({ dates: pt.dates, history: pt.history })); } catch { /* 저장을 못 하면 이번 화면에서만 */ } }
function mpCheckIn() {
  let pt = MP.pts;
  if (!pt && !MP.user) { toast("계정을 확인하고 있어요. 잠시 뒤 다시 눌러 주세요"); return; }
  if (!pt) { pt = MP.pts = mpBuild({}); MP.preview = true; }
  const now = Date.now(), today = new Date(now + 9 * 3600e3).getUTCDate();
  if ((pt.days || []).includes(today)) return;
  pt.days = [...(pt.days || []), today]; pt.streak = (pt.streak || 0) + 1; pt.dates = [...(pt.dates || []), mpKst(now)];
  const add = [{ kind: "att", title: "출석 도장", at: now, p: 10 }];
  if (pt.streak % 30 === 0) add.unshift({ kind: "bonus", title: "30일 개근 보너스", at: now, p: 120 });
  else if (pt.streak % 7 === 0) add.unshift({ kind: "bonus", title: "7일 연속 출석 보너스", at: now, p: 20 });
  add.forEach(h => { pt.total += h.p; if (h.kind === "att") pt.att = (pt.att || 0) + h.p; else pt.bonus = (pt.bonus || 0) + h.p; });
  pt.history = [...add, ...(pt.history || [])]; mpSave(pt);
  MP.stamp = true; render(); MP.stamp = false;
  toast((add.length > 1 ? `출석 완료! 보너스까지 +${add.reduce((a, h) => a + h.p, 0)}P` : "출석 완료! +10P") + (MP.preview ? " (미리보기)" : ""));
}

// 회원 탈퇴 확인 창. 서버의 탈퇴 기능(DELETE /api/me)이 아직 없으면 안내만 한다
function mpLeave() {
  document.querySelector("dialog.mpleave")?.remove();
  const d = document.createElement("dialog"); d.className = "mpleave";
  d.innerHTML = `<h3>정말 탈퇴할까요?</h3>
    <p class="muted">탈퇴하면 아래 내용이 모두 사라지고, 같은 이메일로 다시 가입해도 되살릴 수 없어요.</p>
    <ul><li>🪙 모은 포인트와 바꾸지 않은 쿠폰</li><li>📅 출석 기록과 연속 출석 일수</li><li>🏠 우리 집 주소와 알림 설정</li><li>📝 제보 내역(내가 보낸 제보 목록)</li></ul>
    <label class="mpagree"><input type="checkbox"> 위 내용을 확인했어요</label>
    <div class="mpbtns"><button class="sub-btn" value="no">취소</button><button class="mpdanger" value="yes" disabled>탈퇴하기</button></div>`;
  document.body.appendChild(d); d.showModal();
  const ok = d.querySelector(".mpdanger");
  d.querySelector("input").onchange = e => ok.disabled = !e.target.checked;
  d.querySelector("[value=no]").onclick = () => d.close();
  d.onclose = () => d.remove();
  ok.onclick = async () => {
    ok.disabled = true; ok.textContent = "처리하고 있어요…";
    const r = await fetch("/api/me", { method: "DELETE", headers: { Authorization: `Bearer ${S.token}` } }).catch(() => null);
    d.close();
    if (r && r.ok) { toast("탈퇴했어요. 그동안 고마웠어요"); logout(); setTimeout(() => location.href = "/", 1200); }
    else toast(r && (r.status === 404 || r.status === 405) ? "탈퇴 기능은 아직 준비 중이에요" : "탈퇴하지 못했어요. 잠시 뒤 다시 해 주세요");
  };
}

function renderMypage() {
  const el = $("mp");
  if (!el) return;
  if (!S.logged) {
    el.innerHTML = `<div class="card alcard alneed"><h1>내 숨길</h1>
      <p class="muted">${S.checking ? "로그인을 확인하고 있어요…" : "내 숨길은 로그인해야 볼 수 있어요."}</p>
      ${S.checking ? "" : `<div class="btnrow"><button class="cta" data-act="login">로그인 · 회원가입</button><button class="sub-btn" data-act="toMap">예보로 가기</button></div>`}</div>`;
    return;
  }
  mpLoad(); mpRestore();
  const u = MP.user, pt = MP.pts, mon = mpMonth();
  const kakao = u && (u.app_metadata?.provider === "kakao" || (u.identities || []).some(i => i.provider === "kakao"));
  el.innerHTML = `<div class="mpgrid">
    <div class="mpcol">${mpMe(u, kakao)}${mpHero(pt, mon)}</div>
    ${mpAttend(pt)}
    ${mpSide(pt)}
  </div>`;
  el.querySelectorAll("[data-mptab]").forEach(b => b.onclick = () => { MP.tab = b.dataset.mptab; renderMypage(); });
  el.querySelectorAll("[data-mpmon]").forEach(b => b.onclick = () => { MP.mon = Math.max(0, Math.min(12, MP.mon + Number(b.dataset.mpmon))); renderMypage(); });
  el.querySelectorAll("[data-mpside]").forEach(b => b.onclick = () => { MP.side = b.dataset.mpside; renderMypage(); });
  el.querySelectorAll("[data-mpcheck]").forEach(b => b.onclick = mpCheckIn);
  el.querySelector("[data-mpleave]").onclick = mpLeave;
}

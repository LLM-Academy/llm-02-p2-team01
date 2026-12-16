// 나의 포인트(screens/mypage.html, 예전 이름 내 숨길·마이페이지). resident.js 보다 먼저 불러온다. S, HOME, sb, esc, zoneName, $ 는 resident.js 에 있다.
//
// 오른쪽 위 포인트 칩과 내 메뉴(usermenu.js)로만 들어온다(탭줄에는 두지 않는다).
// 출석은 "출석 도장 찍기" 단추로 한다(작업자 결정, 2026-12-13. BM 최종본의 "예보를 보면 출석"과 다르다).
// 출석·포인트는 서버(backend/points.py: GET /api/me/points, POST /api/me/attend)에서 받는다. 못 받으면 "불러오지 못했어요 · 다시 시도"를 보여 준다. 가상 숫자를 넣지 않는다.
// 포인트 규칙의 숫자는 BM 최종본(research/1211/1211_BM모델_최종본.md 14절)의 가정값이다.
// 그림은 아래 탭바(mobile.css)와 같은 선 굵기로 직접 그렸다
const mpIcon = d => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
const MP_I = {
  cal: mpIcon('<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 10h17M8 2.5V6M16 2.5V6M9 15l2.2 2.2L15 13.5"/>'),
  fire: mpIcon('<path d="M12 21.5a6.5 6.5 0 0 0 6.5-6.5c0-4.5-4.2-6.5-5.2-12-3.3 2-4.3 5-4 7.5-1.1-.4-1.8-1.3-2-2.5A8.6 8.6 0 0 0 5.5 15a6.5 6.5 0 0 0 6.5 6.5z"/><path d="M12 21.5a2.7 2.7 0 0 0 2.7-2.7c0-1.9-1.7-2.5-2.3-4.3-1.7 1.2-3.1 2.5-3.1 4.3A2.7 2.7 0 0 0 12 21.5z"/>'),
  cup: mpIcon('<path d="M7 3.5h10V10a5 5 0 0 1-10 0zM7 5.5H3.5V7A3.5 3.5 0 0 0 7 10.5M17 5.5h3.5V7a3.5 3.5 0 0 1-3.5 3.5M12 15v5.5M8 20.5h8"/>'),
  check: mpIcon('<circle cx="12" cy="12" r="9"/><path d="m8 12.3 2.8 2.7L16 9.5"/>'),
  ticket: mpIcon('<path d="M3 6.5h18V10a2 2 0 0 0 0 4v3.5H3V14a2 2 0 0 0 0-4zM14.5 6.5v2M14.5 11v2M14.5 15.5v2"/>'),
  gift: mpIcon('<path d="M4 12v8.5h16V12M2.5 7.5h19V12h-19zM12 7.5v13M12 7.5C10 7.5 7 7 7 5s3.5-2.5 5 2.5C13.5 2.5 17 3 17 5s-3 2.5-5 2.5z"/>'),
  coin: mpIcon('<circle cx="12" cy="12" r="9"/><path d="M10 16.5v-9h2.8a2.7 2.7 0 0 1 0 5.4H10"/>'),
  user: mpIcon('<circle cx="12" cy="8" r="4"/><path d="M4.5 20.5c.8-4 3.8-6 7.5-6s6.7 2 7.5 6"/>'),
  home: mpIcon('<path d="m3 11 9-7.5 9 7.5M5.5 9v11.5h13V9M10 20.5v-6h4v6"/>'),
  bell: mpIcon('<path d="M6 10a6 6 0 0 1 12 0c0 5 2 6.5 2 6.5H4S6 15 6 10zM10 20a2.2 2.2 0 0 0 4 0"/>'),
  note: mpIcon('<path d="M6 2.5h8l4.5 4.5v14.5H6zM14 2.5V7h4.5M9 12h6M9 16h6"/>'),
};
const MP_EARN = [
  [MP_I.cal, "출석 도장", "+10P"],
  [MP_I.fire, "7일 연속 출석", "+20P"],
  [MP_I.cup, "30일 개근", "+120P"],
  [MP_I.check, "오늘 처음 반영된 제보", "+50P"],
  [MP_I.check, "오늘 두 번째로 반영된 제보", "+100P"],
];
const MP_RULES = [
  "제보가 <b>예보에 반영</b>되면 포인트를 줘요.<br>30분 안에 같은 동 이웃 3명이 모이면 반영돼요.",
  "같은 냄새를 30분 안에 다시 보내면 한 번으로 세요.",
  "제보 보상은 하루 2건, 한 달 450P까지예요.",
  "거짓 제보로 확인되면 포인트가 취소돼요.",
  "적립한 날부터 1년 뒤 사라져요.<br>사라지기 30일 전부터 '30일 내 소멸'에 보여요.",
  "1,000P부터 바꿀 수 있어요.<br>현금으로는 바꿀 수 없어요.",
  "다른 사람에게 넘길 수 없고, 탈퇴하면 사라져요.",
  "만 14세 미만은 포인트를 받을 수 없어요.",
];
// pts: 서버의 포인트·출석 자료(GET /api/me/points). 받기 전이나 못 받으면 null 이고, 그동안은 "불러오는 중…"(못 받으면 다시 시도 단추)으로 그린다. 모양은 아래와 같다
//   { total, att, bonus, report,        모은 포인트 합계와 출석·보너스(연속 출석, 화면에서는 출석에 합친다)·제보로 나눈 값
//     month: { report },                이번 달 제보 보상(한 달 450P 한도)
//     streak, days: [1, 3, ...],        연속 출석 일수, 이번 달 출석한 날
//     months: { "2026-11": [2, 5, ...] }, 지난달들 출석한 날(달력 ‹ › 로 넘겨 본다)
//     expiring,                         30일 안에 사라질 포인트
//     history: [{ kind: "att"|"bonus"|"report"|"use", title, at, p }] }  at: ms, p: 받은(+)·쓴(-) 포인트
const MP = { user: null, alert: null, busy: {}, err: {}, pts: null, tab: "all", mon: 0, stamp: false, side: null };  // side: 오른쪽 칸 "hist"(포인트 내역) | "earn"(받는 법)
const MP_COUPON = 1000, ATTEND_P = 10;
const MP_KIND = { att: [MP_I.cal, "출석"], bonus: [MP_I.fire, "출석"], report: [MP_I.check, "제보"], use: [MP_I.ticket, "사용"] };

// 이메일·가입 방법은 로그인 세션에서, 알림 켜짐·꺼짐은 알림 설정 서버(/api/me/alerts)에서, 포인트는 /api/me/points 에서 받는다.
// 셋을 따로 받는다: 받는 중(busy)이거나, 이미 받았거나, 못 받았으면(err) 다시 부르지 않는다. 못 받은 칸은 "다시 시도"를 누르면(retry) 다시 받는다
const MP_GET = path => fetch(path, { headers: { Authorization: `Bearer ${S.token}` } }).then(r => r.ok ? r.json() : Promise.reject());
function mpLoad(retry) {
  if (!S.token) return;
  if (retry) MP.err = {};
  const go = (k, has, get, put, redraw) => {
    if (has || MP.busy[k] || MP.err[k]) return;
    MP.busy[k] = true;
    get().then(put).catch(() => { MP.err[k] = true; }).finally(() => { MP.busy[k] = false; redraw(); });
  };
  go("user", MP.user, () => sb ? sb.auth.getUser().then(({ data }) => data.user || Promise.reject()) : Promise.reject(), u => { MP.user = u; }, renderMypage);
  go("alert", MP.alert, () => MP_GET("/api/me/alerts"),
    j => { MP.alert = j.settings ? (j.settings.on === false ? "꺼짐" : "켜짐") : "설정 전"; }, renderMypage);  // 켜짐·꺼짐만 보인다(기준·장소는 알림 화면에서)
  go("pts", MP.pts, () => MP_GET("/api/me/points"), j => { MP.pts = j; }, render);  // render: 오른쪽 위 포인트 칩도 같이 고친다
}
// 못 받은 칸에 붙이는 "다시 시도" 단추(renderMypage 가 data-mpretry 에 연결한다)
const MP_RETRY = `<button class="mpretry" type="button" data-mpretry>다시 시도</button>`;
const mpFail = `<span class="mpfail">불러오지 못했어요 · ${MP_RETRY}</span>`;

// 이번 달 달력(한국 시간). 출석한 날(days)을 칠하고, 연속 출석이 이어지면 받을 보너스 날을 금색으로 표시한다
function mpCalendar(days = [], streak = 0, on = false, off = 0) {
  const now = new Date(Date.now() + 9 * 3600e3), k = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - off, 1));
  const y = k.getUTCFullYear(), m = k.getUTCMonth(), today = off ? 0 : now.getUTCDate();
  if (off) on = false;  // 지난달에는 오늘 칸·보너스 날이 없다
  const first = new Date(Date.UTC(y, m, 1)).getUTCDay(), last = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
  const n7 = on && mpNext(streak, 7, days.includes(today)), n30 = on && mpNext(streak, 30, days.includes(today));
  // 출석한 날: 날짜는 왼쪽 위에 작게, 가운데에 빨간 '출석' 도장. 오늘 아직이면 별 단추
  const STAR = `<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M12 3.2l2.6 5.4 5.9.8-4.3 4.1 1 5.8L12 16.6l-5.2 2.7 1-5.8-4.3-4.1 5.9-.8z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>`;
  const stamp = (d, now) => `<b>${d}</b><em class="mpstamp${now ? " big" : ""}${now && MP.stamp ? " new" : ""}" aria-label="${d}일 출석">출석</em>`;
  const wd = n => ["sun", "", "", "", "", "", "sat"][(first + n - 1) % 7];
  const cells = [...Array(first).fill('<span class="x"></span>'),
    ...Array.from({ length: last }, (_, i) => {
      const d = i + 1, done = days.includes(d);
      const gift = !done && (n30 && n30.day === d ? 120 : n7 && n7.day === d ? 20 : 0);
      if (d === today) return done ? `<span class="today stamped">${stamp(d, true)}</span>`
        : `<button class="today ${wd(d)}" data-mpcheck aria-label="${d}일 출석하기" title="눌러서 출석하기"><b>${d}</b>${STAR}${gift ? `<i>${MP_I.gift}+${gift}</i>` : ""}</button>`;
      return done ? `<span class="stamped ${wd(d)}">${stamp(d)}</span>` : `<span class="${gift ? "gift" : ""} ${wd(d)}">${d}${gift ? `<i>${MP_I.gift}+${gift}</i>` : ""}</span>`;
    })];
  while (cells.length % 7) cells.push('<span class="x"></span>');
  return { title: `${y}년 ${m + 1}월`, rows: cells.length / 7, count: days.length,
    html: "일월화수목금토".split("").map((d, i) => `<b class="${["sun", "", "", "", "", "", "sat"][i]}">${d}</b>`).join("") + cells.join("") };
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

// 내 포인트 한 카드: 위 진한 머리(점수·포인트 교환 단추·막대·적립 나눔), 아래 흰 바탕(포인트 내역 | 받는 법 탭, 맨 아래 30일 내 소멸)
function mpWallet(real) {
  const pt = real || { total: 0, att: 0, bonus: 0, report: 0, expiring: 0, history: [] };
  const left = Math.max(0, MP_COUPON - pt.total);
  const coupon = left ? `<button class="mpcoupon" disabled>1,000P부터 포인트 교환</button>`
    : `<a class="mpcoupon" href="https://www.cjone.com/" target="_blank" rel="noopener noreferrer">포인트로 바꾸기</a>`;  // 1,000P가 모이면 CJ ONE 사이트를 새 창으로 연다(2026-12-16 확인)
  return `<section class="mpcard mpwal" aria-label="내 포인트"><div class="mphead">
    <div class="mphtop"><div><b>내 포인트</b><div class="mpbig num">${pt.total.toLocaleString("ko-KR")}<small>P</small></div></div>${coupon}</div>
    <div class="mpbar"><i style="width:${Math.min(100, pt.total / MP_COUPON * 100)}%"></i></div>
    <div class="mpbarl"><span>${!real ? (MP.err.pts ? mpFail : "불러오는 중…") : left ? `포인트 교환까지 <b class="num">${mpP(left)}</b> 남았어요` : "포인트로 바꿀 수 있어요"}</span><span class="num">${mpP(MP_COUPON)}</span></div></div>
    ${mpSide(real)}
    ${real && (MP.side || ((real.history || []).length ? "hist" : "earn")) === "hist" ? `<p class="mpfoot"><span>30일 내 소멸 ${mpP(pt.expiring || 0)}</span></p>` : ""}</section>`;  // 소멸 줄은 포인트 내역 탭에서만
}

function mpHistList(pt) {
  if (!pt || !(pt.history || []).length) return `<div class="mpempty"><span aria-hidden="true">${MP_I.coin}</span><b>아직 포인트 내역이 없어요</b><p class="muted">${pt ? "출석하거나 제보가 예보에 반영되면 여기에 쌓여요." : "포인트가 시작되면 출석과 반영된 제보로 받은 포인트가 여기에 쌓여요."}</p></div>`;
  const tabs = [["all", "전체"], ["att", "출석"], ["report", "제보"], ["use", "사용"]];
  const rows = pt.history.filter(h => MP.tab === "all" || MP_KIND[h.kind][1] === tabs.find(t => t[0] === MP.tab)[1]);
  const sum = { att: (pt.att || 0) + (pt.bonus || 0), report: pt.report || 0 };  // 출석·제보 칩에 모은 포인트를 붙인다
  return `<div class="mpchips">${tabs.map(([k, w]) => `<button data-mptab="${k}" aria-pressed="${MP.tab === k}">${w}${k in sum ? ` <span class="num">${mpP(sum[k])}</span>` : ""}</button>`).join("")}</div>
    <ul class="mphist">${rows.length ? rows.map(h => `<li><span class="mpico" aria-hidden="true">${MP_KIND[h.kind][0]}</span><div>${esc(h.title)}<small>${mpWhen(h.at)}</small></div><b class="num ${h.p < 0 ? "minus" : ""}">${h.p > 0 ? "+" : ""}${mpP(h.p)}</b></li>`).join("") : `<li class="muted">이 종류의 내역이 없어요</li>`}</ul>`;
}
function mpEarn() {
  return `<div class="mpscroll" tabindex="0"><ul class="mpearn">${MP_EARN.map(([i, t, p]) => `<li><span class="mpico" aria-hidden="true">${i}</span><b>${t}</b><em>${p}</em></li>`).join("")}</ul>
    <div class="mprules-box">
      <h3>꼭 알아 두세요</h3>
      <ul class="mprl">${MP_RULES.map(t => `<li>${t}</li>`).join("")}</ul>
    </div></div>`;
}
// 내 포인트 카드 아래 흰 바탕: 포인트 내역과 받는 법을 위 탭으로 바꾼다. 내역이 없으면 받는 법부터 보여 준다
function mpSide(pt) {
  const side = MP.side || (pt && (pt.history || []).length ? "hist" : "earn");
  return `<div class="mpside" aria-label="포인트 내역과 받는 법">
    <div class="mpseg" role="tablist">${[["hist", "포인트 내역"], ["earn", "포인트 받는 법"]].map(([k, w]) => `<button role="tab" data-mpside="${k}" aria-selected="${side === k}">${w}</button>`).join("")}${side === "earn" ? '<small>숫자는 가정</small>' : ""}</div>
    ${side === "hist" ? mpHistList(pt) : mpEarn()}</div>`;
}

// 내 정보: 계정 줄(오른쪽 끝에 작게 회원 탈퇴)과 그 아래 우리 집·냄새 알림 두 칸
function mpMe(u, kakao) {
  const tile = (icon, label, value, href, act) => `<div><span class="mpico" aria-hidden="true">${icon}</span><div><small>${label}</small><b>${value}</b></div><a class="mpact" href="${href}">${act}</a></div>`;
  return `<section class="mpcard mpme" aria-label="내 정보">
    <div class="mpwho"><span class="mpav" aria-hidden="true">${MP_I.user}</span><div><b>${u ? esc(u.email || "이메일 없음") : MP.err.user ? mpFail : "불러오는 중…"}</b><small>${u ? (kakao ? "카카오로 가입했어요" : "이메일로 가입했어요") : ""}</small></div>
      <button class="mpout" data-mpleave>회원 탈퇴</button></div>
    <div class="mptiles">
      ${tile(MP_I.home, "우리 집", esc(HOME.addr || "") || "자료 없음", "/screens/account.html?edit", "바꾸기")}
      ${tile(MP_I.bell, "냄새 알림", MP.alert || (MP.err.alert ? mpFail : "불러오는 중…"), "/screens/alerts.html", MP.alert === "설정 전" ? "켜기" : "설정")}
    </div></section>`;
}

function mpAttend(pt) {
  const k = new Date(Date.now() + 9 * 3600e3), pm = new Date(Date.UTC(k.getUTCFullYear(), k.getUTCMonth() - MP.mon, 1));
  const key = `${pm.getUTCFullYear()}-${String(pm.getUTCMonth() + 1).padStart(2, "0")}`;
  const cal = mpCalendar(!pt ? [] : MP.mon ? (pt.months || {})[key] || [] : pt.days || [], pt ? pt.streak || 0 : 0, !!pt, MP.mon);
  const todayOk = pt && (pt.days || []).includes(new Date(Date.now() + 9 * 3600e3).getUTCDate());
  const btn = todayOk ? `<span class="mpok">${MP_I.check}<b>출석 완료</b> +10P</span>` : `<button class="mpcheck" data-mpcheck>출석 도장 찍기</button>`;
  // 연속 출석 줄 아래에는 가장 가까운 보너스 목표 하나만(7일 연속 +20P, 30일 개근 +120P. 같은 날이면 30일 개근)
  const n7 = pt && mpNext(pt.streak || 0, 7, todayOk), n30 = pt && mpNext(pt.streak || 0, 30, todayOk);
  const goal = pt && (n30.left <= n7.left ? [n30, "30일 개근 보너스 +120P"] : [n7, "7일 연속 보너스 +20P"]);
  const goalLine = !pt ? "시작하면 출석한 날에 도장이 찍혀요."
    : !todayOk && goal[0].left === 0 ? `오늘 출석하면 ${goal[1]}` : `${goal[0].left + (todayOk ? 0 : 1)}번 더 출석하면 ${goal[1]}`;
  const head = `<div class="mpstreak"><span aria-hidden="true">${pt && pt.streak ? MP_I.fire : MP_I.cal}</span><div><b>${!pt ? "출석 기록을 준비하고 있어요" : pt.streak ? `${pt.streak}일 연속 출석 중` : "오늘 첫 출석을 해 보세요"}</b>
    <p class="muted">${goalLine}</p></div>${btn}</div>`;
  return `<section class="mpcard mpcal" aria-label="출석 체크">
    <h2>출석 체크 <span class="mpmon"><button data-mpmon="1" aria-label="이전 달">‹</button><small>${cal.title}</small><button data-mpmon="-1" aria-label="다음 달" ${MP.mon ? "" : "disabled"}>›</button></span></h2>${head}
    <div class="cal" style="grid-template-rows:auto repeat(${cal.rows},minmax(0,1fr))">${cal.html}</div></section>`;
}

// 출석 도장: 서버(POST /api/me/attend)가 오늘(한국 시간) 출석을 남기고 바뀐 포인트 자료를 돌려준다. 하루 한 번이고, 이미 했으면 그대로다
async function mpCheckIn(e) {
  const b = e && e.currentTarget; if (b) b.disabled = true;
  const r = await fetch("/api/me/attend", { method: "POST", headers: { Authorization: `Bearer ${S.token}` } }).catch(() => null);
  const j = r && r.ok ? await r.json().catch(() => null) : null;
  if (!j) { if (b) b.disabled = false; toast("출석 도장을 찍지 못했어요. 잠시 뒤 다시 해 주세요"); return; }
  MP.pts = j;
  MP.stamp = j.got > 0; render(); MP.stamp = false;
  toast(!j.got ? "오늘은 이미 출석했어요" : j.got > ATTEND_P ? `출석 완료! ${j.streak ? `${j.streak}일 연속이라 ` : "연속 출석이라 "}+${j.got}P` : `출석 완료! +${j.got}P`);
}

// 회원 탈퇴 확인 창. 확인하면 서버(DELETE /api/me, backend/points.py)가 계정과 그 계정의 자료를 지운다
function mpLeave() {
  document.querySelector("dialog.mpleave")?.remove();
  const d = document.createElement("dialog"); d.className = "mpleave";
  d.innerHTML = `<h3>정말 탈퇴할까요?</h3>
    <p class="muted">탈퇴하면 아래 내용이 모두 사라지고, 같은 이메일로 다시 가입해도 되살릴 수 없어요.</p>
    <ul><li>${MP_I.coin}모은 포인트</li><li>${MP_I.cal}출석 기록과 연속 출석 일수</li><li>${MP_I.home}우리 집 주소와 알림 설정</li><li>${MP_I.note}제보 내역(내가 보낸 제보 목록)</li></ul>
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
    el.innerHTML = `<div class="card alcard alneed"><h1>내 포인트</h1>
      <p class="muted">${S.checking ? "로그인을 확인하고 있어요…" : "내 포인트는 로그인해야 볼 수 있어요."}</p>
      ${S.checking ? "" : `<div class="btnrow"><button class="cta" data-act="login">로그인 · 회원가입</button><button class="sub-btn" data-act="toMap">예보로 가기</button></div>`}</div>`;
    return;
  }
  mpLoad();
  const u = MP.user, pt = MP.pts;
  const kakao = u && (u.app_metadata?.provider === "kakao" || (u.identities || []).some(i => i.provider === "kakao"));
  el.innerHTML = `<div class="mpgrid">
    <div class="mpcol">${mpMe(u, kakao)}${mpAttend(pt)}</div>
    ${mpWallet(pt)}
  </div>`;  // 왼쪽: 내 정보·출석 체크, 오른쪽: 내 포인트(2026-12-16 확인)
  el.querySelectorAll("[data-mptab]").forEach(b => b.onclick = () => { MP.tab = b.dataset.mptab; renderMypage(); });
  el.querySelectorAll("[data-mpmon]").forEach(b => b.onclick = () => { MP.mon = Math.max(0, Math.min(12, MP.mon + Number(b.dataset.mpmon))); renderMypage(); });
  el.querySelectorAll("[data-mpside]").forEach(b => b.onclick = () => { MP.side = b.dataset.mpside; renderMypage(); });
  el.querySelectorAll("[data-mpcheck]").forEach(b => b.onclick = mpCheckIn);
  el.querySelector("[data-mpleave]").onclick = mpLeave;
  el.querySelectorAll("[data-mpretry]").forEach(b => b.onclick = () => { mpLoad(true); renderMypage(); });
}

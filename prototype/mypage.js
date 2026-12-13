// 마이페이지(screens/mypage.html). resident.js 보다 먼저 불러온다. S, HOME, sb, esc, zoneName, $ 는 resident.js 에 있다.
//
// 오른쪽 위 "포인트 | 마이페이지" 단추로만 들어온다(탭줄에는 두지 않는다).
// 출석·포인트는 서버 기능이 아직 없어서 "준비 중"으로 보여 준다. 가상 숫자를 넣지 않는다.
// 포인트 규칙의 숫자는 BM 최종본(research/1211/1211_BM모델_최종본.md 14절)의 가정값이다.
const MP_EARN = [
  ["📅", "우리 동네 예보 확인", "하루 10P"],
  ["🔥", "7일 연속 출석", "+20P"],
  ["🏆", "30일 개근", "+120P"],
  ["✅", "예보에 반영된 제보", "50P · 100P"],
];
const MP_RULES = [
  "<b>이웃 3명</b>의 제보가 모여 예보에 반영되면 포인트를 줘요. 혼자 제보하면 받을 수 없어요.",
  "같은 계정은 한 명으로 세요. 30분 안에 같은 동·같은 냄새를 다시 보내면 세지 않아요.",
  "거짓 제보로 확인되면 포인트가 취소돼요.",
  "적립한 날부터 1년 뒤 사라져요. 30일 전에 알려 드려요.",
  "1,000P부터 쿠폰으로 바꿔요. 현금으로는 바꿀 수 없어요.",
  "다른 사람에게 넘길 수 없고, 탈퇴하면 사라져요.",
  "만 14세 미만은 포인트를 받을 수 없어요.",
];
const MP_LV = { 3: "보통(3단계) 이상", 4: "짙음(4단계) 이상", 5: "매우 짙음(5단계)만" };
const MP = { user: null, alert: null, loading: false };

// 이메일·가입 방법은 로그인 세션에서, 알림 단계는 알림 설정 서버(/api/me/alerts)에서 받는다
function mpLoad() {
  if (MP.loading || !S.token) return; MP.loading = true;
  sb?.auth.getUser().then(({ data }) => { MP.user = data.user || null; renderMypage(); }).catch(() => { });
  fetch("/api/me/alerts", { headers: { Authorization: `Bearer ${S.token}` } }).then(r => r.ok ? r.json() : Promise.reject())
    .then(j => { MP.alert = j.settings ? (j.settings.on === false ? "끔" : MP_LV[j.settings.lv] || MP_LV[4]) : "설정 전"; renderMypage(); })
    .catch(() => { MP.alert = "불러오지 못했어요"; renderMypage(); });
}

// 이번 달 달력(한국 시간). 출석 기록이 아직 없어 오늘만 표시한다
function mpCalendar() {
  const k = new Date(Date.now() + 9 * 3600e3), y = k.getUTCFullYear(), m = k.getUTCMonth(), today = k.getUTCDate();
  const first = new Date(Date.UTC(y, m, 1)).getUTCDay(), days = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
  const cells = [...Array(first).fill('<span class="x"></span>'),
    ...Array.from({ length: days }, (_, i) => i + 1 === today ? `<span class="today">${i + 1}<i>오늘</i></span>` : `<span>${i + 1}</span>`)];
  while (cells.length % 7) cells.push('<span class="x"></span>');
  return { title: `${y}년 ${m + 1}월`, rows: cells.length / 7,
    html: "일월화수목금토".split("").map(d => `<b>${d}</b>`).join("") + cells.join("") };
}

// 이번 달 내 제보(제보 내역과 같은 자료). 취소한 제보는 세지 않는다
function mpMonth() {
  const k = new Date(Date.now() + 9 * 3600e3), start = Date.UTC(k.getUTCFullYear(), k.getUTCMonth(), 1) - 9 * 3600e3;
  const rows = (S.mine || []).filter(r => r.status !== "canceled" && (r.created || r.at) >= start);
  return { n: rows.length, on: rows.filter(r => r.status === "applied").length };
}

function renderMypage() {
  const el = $("mp");
  if (!el) return;
  if (!S.logged) {
    el.innerHTML = `<div class="card alcard alneed"><h1>마이페이지</h1>
      <p class="muted">${S.checking ? "로그인을 확인하고 있어요…" : "마이페이지는 로그인해야 볼 수 있어요."}</p>
      ${S.checking ? "" : `<div class="btnrow"><button class="cta" data-act="login">로그인 · 회원가입</button><button class="sub-btn" data-act="toMap">예보로 가기</button></div>`}</div>`;
    return;
  }
  mpLoad();
  const cal = mpCalendar(), mon = mpMonth(), u = MP.user;
  const kakao = u && (u.app_metadata?.provider === "kakao" || (u.identities || []).some(i => i.provider === "kakao"));
  el.innerHTML = `<div class="mpgrid">
    <div class="mpcol">
      <section class="mpcard mphero" aria-label="내 포인트">
        <div class="mprow"><b>내 포인트</b><span class="mptag">준비 중</span></div>
        <div class="mpbig">— <small>P</small></div>
        <p class="mpsub">포인트는 준비하고 있어요. 시작하면 여기에서 모은 포인트와 쿠폰까지 남은 포인트를 볼 수 있어요.</p>
        <div class="mpbar"><i style="width:0"></i></div>
        <div class="mpline"><span>이번 달 내 제보</span><b class="num">${S.mine ? `${mon.n}건 · 예보에 반영 ${mon.on}건` : "불러오는 중…"}</b></div>
        <button class="mpbtn" disabled>1,000P부터 쿠폰으로 바꿀 수 있어요</button>
      </section>
      <section class="mpcard mpgrow" aria-label="포인트 내역">
        <h2>포인트 내역</h2>
        <div class="mpempty"><span aria-hidden="true">🪙</span><b>아직 포인트 내역이 없어요</b><p class="muted">포인트가 시작되면 출석과 반영된 제보로 받은 포인트가 여기에 쌓여요.</p></div>
      </section>
    </div>
    <section class="mpcard mpcal" aria-label="출석 체크">
      <h2>출석 체크 <small>${cal.title}</small></h2>
      <div class="mpstreak"><span aria-hidden="true">📅</span><div><b>출석 기록을 준비하고 있어요</b><p class="muted">시작하면 우리 동네 예보를 확인한 날이 여기에 칠해져요.</p></div></div>
      <div class="cal" style="grid-template-rows:auto repeat(${cal.rows},1fr)">${cal.html}</div>
      <p class="mpnote">출석은 버튼이 아니라 <b>우리 동네 예보를 확인하면</b> 하루 한 번 자동으로 돼요. 하루라도 빠지면 연속 일수가 처음부터 다시 시작해요.</p>
    </section>
    <div class="mpcol">
      <section class="mpcard mpgrow mprules" aria-label="포인트 규칙">
        <h2>포인트 받는 법 <small>숫자는 가정</small></h2>
        <ul class="mpearn">${MP_EARN.map(([i, t, p]) => `<li><span aria-hidden="true">${i}</span><b>${t}</b><em>${p}</em></li>`).join("")}</ul>
        <p class="mpsmall">제보 포인트는 하루 2번, 한 달 450P까지 받아요.</p>
        <h2 class="mph2">꼭 알아 두세요</h2>
        <ul class="mprl">${MP_RULES.map(t => `<li>${t}</li>`).join("")}</ul>
        <div class="mpfund">🏛️ 포인트는 서구청 예산으로 드릴 예정이에요 <span class="mptag as">가정</span><br><span class="muted">예산이 다 차면 새로 쌓이는 포인트는 멈추고, 이미 쌓인 포인트는 쓸 수 있어요.</span></div>
      </section>
      <section class="mpcard mpinfo" aria-label="내 정보">
        <h2>내 정보</h2>
        <dl>
          <dt>계정</dt><dd>${u ? esc(u.email || "이메일 없음") : "불러오는 중…"}</dd><dd class="muted">${u ? (kakao ? "카카오 가입" : "이메일 가입") : ""}</dd>
          <dt>우리 집</dt><dd>${esc(HOME.addr || "")}</dd><dd><a href="/screens/account.html?edit">바꾸기</a></dd>
          <dt>알림</dt><dd>${MP.alert || "불러오는 중…"}</dd><dd><a href="/screens/alerts.html">설정</a></dd>
        </dl>
        <button class="mplogout" data-act="logout">로그아웃</button>
      </section>
    </div>
  </div>`;
}

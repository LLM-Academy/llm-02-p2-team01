// 지난 예보(screens/history.html): 지나간 날짜마다 그 동의 하루 단계와 제보한 주민 수를 날짜별로 본다.
// resident.js 보다 먼저 불러온다. S, D, F, WORD, KINDS, zoneName, esc 는 resident.js 에 있다.
//
// 자료는 서버(/api/history)에서 받는다: 날짜마다 1시간 예측 단계(hours, 그 시각에 가장 가까운 예보)와 3시간 칸(blocks)의
// 제보한 서로 다른 계정 수(거짓 의심으로 걸러 낸 제보는 빼고). 예보 기록이 없는 칸은 "자료 없음"이다.
const HS = { week: 0, day: 0, hour: null, zone: null, data: {}, err: {} };
const HS_WEEKS = 4;          // 4주 전까지 본다
const HS_BLOCK = 3;          // 3시간씩 묶는다(하루 8칸)
const HS_DOW = ["일", "월", "화", "수", "목", "금", "토"];

// 한국 시간 기준 오늘 0시에서 n일 전 날짜
function hsDate(n) {
  const k = new Date(Date.now() + 9 * 3600e3);
  return new Date(Date.UTC(k.getUTCFullYear(), k.getUTCMonth(), k.getUTCDate() - n));
}
const hsKey = d => d.toISOString().slice(0, 10);
const hsLabel = d => `${d.getUTCMonth() + 1}월 ${d.getUTCDate()}일 (${HS_DOW[d.getUTCDay()]})`;
const hsDot = d => `${d.getUTCFullYear()}.${String(d.getUTCMonth() + 1).padStart(2, "0")}.${String(d.getUTCDate()).padStart(2, "0")}`;
function hsHour(h) {
  if (h === 0 || h === 24) return "자정";
  if (h < 6) return `새벽 ${h}시`;
  if (h < 12) return `오전 ${h}시`;
  if (h === 12) return "낮 12시";
  return h < 18 ? `오후 ${h - 12}시` : h < 21 ? `저녁 ${h - 12}시` : `밤 ${h - 12}시`;
}
// h시와 같은 단계가 이어지는 때: [시작 시각, 끝나는 시각)
function hsRun(hours, h) {
  let a = h, b = h + 1;
  while (a > 0 && hours[a - 1] === hours[h]) a--;
  while (b < 24 && hours[b] === hours[h]) b++;
  return [a, b];
}

// 그 동의 지난 4주 자료를 한 번 받아 둔다. 받으면 다시 그린다
function hsLoad(zid) {
  if (HS.data[zid] || HS.data[zid] === null || HS.err[zid]) return;  // 실패하면 바로 다시 부르지 않는다(동을 바꾸거나 화면을 다시 열면 부른다)
  HS.data[zid] = null;
  fetch(`/api/history?zone=${encodeURIComponent(zid)}&days=${HS_WEEKS * 7}`).then(r => r.ok ? r.json() : Promise.reject())
    .then(j => { HS.data[zid] = Object.fromEntries(j.days.map(x => [x.date, x])); delete HS.err[zid]; renderHistory(); })
    .catch(() => { delete HS.data[zid]; HS.err[zid] = true; renderHistory(); });
}
// 하루 자료: 3시간 칸마다 단계(없으면 null)와 제보한 사람 수
function hsDay(zid, d) {
  const x = (HS.data[zid] || {})[hsKey(d)];
  // kinds: 그날 들어온 냄새 이름(제보한 사람이 많은 순). 요약 카드에만 칩으로 보이고, 3시간 칸은 제보한 주민 수만 보인다. 예전 서버는 kind(가장 많은 냄새 하나)만 주므로 그때는 그것만 쓴다
  if (x) return { d, hours: x.hours, blocks: x.blocks, top: x.top, total: x.total, kinds: x.kinds || (x.kind ? [x.kind] : []), recalc: !!x.recalc };
  return { d, blocks: Array.from({ length: 24 / HS_BLOCK }, (_, i) => ({ h: i * HS_BLOCK, lv: null, people: 0 })), top: null, total: 0, kinds: [] };
}

// 냄새 이름을 짧게(서버 backend/report_check.py SMELL_KO). 끝의 "냄새"만 떼면 "음식물 썩는"·"타는"처럼 어색해 정해 둔 말을 쓴다
// 제보 화면에서 고르는 냄새는 5가지(resident.js KINDS)라 이름도 그 화면에 맞춘다(서버 "하수·분뇨" → "분뇨·하수").
// 예전에 받던 "타는 냄새"는 지금 고를 수 없어 "다림질·탄"으로 묶고, 묶여서 겹친 이름은 한 번만 쓴다
const HS_SHORT = { "하수·분뇨 냄새": "분뇨·하수", "화학약품 냄새": "화학약품", "음식물 썩는 냄새": "음식물", "다림질·탄 냄새": "다림질·탄", "타는 냄새": "다림질·탄" };
const hsList = ks => [...new Set((ks || []).map(k => HS_SHORT[k] || k))];

function renderHistory() {
  const el = $("hs");
  if (!el) return;
  if (HS.zone !== S.zone) { HS.zone = S.zone; HS.day = 0; HS.hour = null; delete HS.err[S.zone]; }
  hsLoad(S.zone);
  if (!HS.data[S.zone]) { el.innerHTML = `<div class="card"><p class="muted">${HS.err[S.zone] ? "이력을 불러오지 못했어요. 잠시 뒤 다시 열어 주세요." : "지난 기록을 불러오고 있어요…"}</p></div>`; return; }
  const zid = S.zone, start = 1 + HS.week * 7;   // 어제부터 거꾸로 7일
  const days = Array.from({ length: 7 }, (_, i) => hsDay(zid, hsDate(start + i)));
  const x = days[HS.day];
  const hm = h => `${String(h).padStart(2, "0")}:00`;
  const span = (a, b) => `${hm(a)} – ${hm(b)}`;
  const calm = x.top === 1;   // 하루 내내 1단계(냄새 거의 없음)
  const sq = v => v ? `<i class="hssq" style="background:${F[v]}"></i>` : "";
  const name = zoneName(zid) + (isHome() ? " · 우리 집" : "");
  const first = hsDate(start + 6), last = hsDate(start);
  const md = d => `${String(d.getUTCMonth() + 1).padStart(2, "0")}.${String(d.getUTCDate()).padStart(2, "0")}`;
  const longDay = d => `${d.getUTCMonth() + 1}월 ${d.getUTCDate()}일 ${HS_DOW[d.getUTCDay()]}요일`;
  // 위 날짜 줄은 왼쪽이 오래된 날. days 는 어제부터 거꾸로라 뒤집어 그린다(data-day 는 days 의 자리)
  const order = days.map((y, i) => [y, i]).reverse();
  // 0시부터 23시까지 한 줄. 칸 색은 예보 색이고, 누른 시각과 같은 단계가 이어지는 때를 아래 한 줄로 말한다. 처음에는 가장 짙었던 때를 고른다
  const hours = x.hours || x.blocks.flatMap(b => Array(HS_BLOCK).fill(b.lv));
  const h = HS.hour ?? Math.max(0, hours.indexOf(x.top)), lv = hours[h], [ha, hb] = hsRun(hours, h);
  const say = `${hb - ha === 24 ? "하루 내내" : `${hsHour(ha)}부터 ${hsHour(hb)}까지`} ${lv === 1 ? "<b>1단계</b>로 냄새가 거의 없었어요" : lv ? `<b>${lv}단계 · ${WORD[lv]}</b>이었어요` : "예보 기록이 없어요"}`;

  el.innerHTML = `
    <div class="hshead">
      <div>
        <h1>지난 예보</h1>
        <p class="muted">우리 동네 날짜별 냄새 예측과 주민 제보를 한눈에 확인해요</p>
      </div>
      <div class="hsctl">
        <span class="hspill">${esc(name)}</span>
        <span class="hspill hsweek" role="group" aria-label="주 고르기">
          <button class="hsnav" data-wk="1" ${HS.week >= HS_WEEKS - 1 ? "disabled" : ""} aria-label="이전 주">‹</button>
          <b class="num">${hsDot(first)} – ${hsDot(last).slice(5)}</b>
          <button class="hsnav" data-wk="-1" ${HS.week === 0 ? "disabled" : ""} aria-label="다음 주">›</button>
        </span>
      </div>
    </div>
    <section class="card hsdays" aria-label="날짜 고르기">${order.map(([y, i]) => `<button data-day="${i}" aria-current="${i === HS.day}">
      <span class="num hsd">${md(y.d)} <em>${HS_DOW[y.d.getUTCDay()]}</em></span>
      <b>${y.top ? `${sq(y.top)}${y.top}단계` : "없음"}</b>${y.top ? `<span class="hsw">${WORD[y.top]}</span>` : ""}
      <small>${y.total ? `제보 ${y.total}명` : "&nbsp;"}</small></button>`).join("")}</section>
    <section class="card hssum">
      <div class="hsmain"><span class="muted">${longDay(x.d)} · ${esc(zoneName(zid))}</span>
        <strong>${!x.top ? "이날은 예보 기록이 없어요" : calm ? "하루 내내 냄새가 거의 없었어요" : `최고 ${x.top}단계 · ${WORD[x.top]}이었어요`}</strong></div>
      <div class="hsstat"><span class="muted">하루 제보 주민</span><strong><b class="num">${x.total}</b>명</strong></div>
      <div class="hsstat"><span class="muted">제보된 악취</span>${x.kinds.length ? `<div class="hschips">${hsList(x.kinds).map(k => `<span>${esc(k)}</span>`).join("")}</div>` : `<strong class="hsnone">없음</strong>`}</div>
    </section>
    <section class="card hsday" aria-label="시간대별 예측 단계">
      <div class="hsline">${hours.map((v, i) => `<button data-hour="${i}" class="${i >= ha && i < hb ? "on" : ""}" aria-pressed="${i === h}" aria-label="${hsHour(i)} ${v ? `${v}단계 ${WORD[v]}` : "자료 없음"}"><span class="num">${i}</span><i style="${v ? `background:${F[v]}` : ""}"></i></button>`).join("")}</div>
      <p class="hssay" aria-live="polite">${sq(lv)}<span>${say}</span></p>
    </section>
    <p class="muted hsnote">시각을 누르면 그때 예측 단계를 알려 드려요. 빗금은 자료가 없는 시각이에요.${x.recalc ? " · 예보 저장 전이라 실제 바람으로 채운 날이에요." : ""}</p>`;
  el.querySelectorAll("[data-day]").forEach(b => b.onclick = () => { HS.day = +b.dataset.day; HS.hour = null; renderHistory(); });
  el.querySelectorAll("[data-hour]").forEach(b => b.onclick = () => { HS.hour = +b.dataset.hour; renderHistory(); el.querySelector(`[data-hour="${HS.hour}"]`).focus({ preventScroll: true }); });
  el.querySelectorAll("[data-wk]").forEach(b => b.onclick = () => { HS.week = Math.max(0, Math.min(HS_WEEKS - 1, HS.week + +b.dataset.wk)); HS.day = 0; HS.hour = null; renderHistory(); });
}

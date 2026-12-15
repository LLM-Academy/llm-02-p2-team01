// 지난 예보(screens/history.html): 지나간 날짜마다 그 동의 하루 단계와 제보한 주민 수를 날짜별로 본다.
// resident.js 보다 먼저 불러온다. S, D, F, WORD, KINDS, zoneName, esc 는 resident.js 에 있다.
//
// 자료는 서버(/api/history)에서 받는다: 날짜마다 3시간 칸의 가장 높은 예측 단계(그 시각에 가장 가까운 예보)와
// 제보한 서로 다른 계정 수(거짓 의심으로 걸러 낸 제보는 빼고). 예보 기록이 없는 칸은 "자료 없음"이다.
const HS = { week: 0, day: 0, zone: null, data: {}, err: {} };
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
const hsRange = (a, b) => `${hsHour(a)}~${b === 24 ? "자정" : `${b > 12 ? b - 12 : b}시`}`;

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
  if (x) return { d, blocks: x.blocks, top: x.top, total: x.total, kind: x.kind };
  return { d, blocks: Array.from({ length: 24 / HS_BLOCK }, (_, i) => ({ h: i * HS_BLOCK, lv: null, people: 0 })), top: null, total: 0, kind: null };
}

function renderHistory() {
  const el = $("hs");
  if (!el) return;
  if (HS.zone !== S.zone) { HS.zone = S.zone; HS.day = 0; delete HS.err[S.zone]; }
  hsLoad(S.zone);
  if (!HS.data[S.zone]) { el.innerHTML = `<div class="card"><p class="muted">${HS.err[S.zone] ? "이력을 불러오지 못했어요. 잠시 뒤 다시 열어 주세요." : "지난 기록을 불러오고 있어요…"}</p></div>`; return; }
  const zid = S.zone, start = 1 + HS.week * 7;   // 어제부터 거꾸로 7일
  const days = Array.from({ length: 7 }, (_, i) => hsDay(zid, hsDate(start + i)));
  const x = days[HS.day], maxP = Math.max(1, ...x.blocks.map(b => b.people));
  // 가장 짙은 칸: 단계가 가장 높은 칸들. 붙어 있으면 한 구간으로 읽는다
  const peaks = x.blocks.filter(b => b.lv === x.top);
  const run = [peaks[0]];
  for (const b of peaks.slice(1)) if (b.h === run[run.length - 1].h + HS_BLOCK) run.push(b); else break;
  const pA = run[0].h, pB = run[run.length - 1].h + HS_BLOCK;
  const calm = x.top === 1;   // 하루 내내 1단계(냄새 거의 없음)면 '가장 짙은' 시간대를 말하지 않는다
  const isPeak = b => !!x.top && !calm && b.h >= pA && b.h < pB;   // 예보 기록이 없는 날도 가장 짙은 칸이 없다
  // 제보가 가장 많았던 시간대(사람 수는 칸마다 따로 세서 하루 전체 수와 섞지 않는다)
  const busy = x.blocks.reduce((a, b) => b.people > a.people ? b : a, { people: 0 });
  const withRep = x.blocks.filter(b => b.people);  // 제보가 들어온 칸이 두 칸 이하면 그 시간대를 그대로 말한다
  const repTxt = !withRep.length ? " 이날 들어온 제보는 없어요."
    : withRep.length <= 2 ? ` 제보는 <b>${withRep.map(b => hsRange(b.h, b.h + HS_BLOCK)).join(", ")}</b>에 들어왔어요.`
    : ` 제보는 <b>${hsRange(busy.h, busy.h + HS_BLOCK)}</b>에 가장 많았어요.`;
  const dot = v => v ? `<i class="hsdot" style="background:${F[v]}"></i>` : "";
  const lvTxt = v => v ? `${v}단계 · ${WORD[v]}` : "자료 없음";
  const name = zoneName(zid) + (isHome() ? " (우리 집)" : "");
  const first = hsDate(start + 6), last = hsDate(start);

  el.innerHTML = `
    <div class="hshead">
      <div>
        <h1>지난 예보 <span class="vtag">예측</span></h1>
        <p class="muted">지나간 날의 <b>하루 예측 단계</b>와 <b>제보한 주민 수</b>를 날짜별로 확인해요.</p>
      </div>
      <div class="hsweek" role="group" aria-label="주 고르기">
        <span class="hszone">${esc(name)}</span>
        <button class="hsnav" data-wk="1" ${HS.week >= HS_WEEKS - 1 ? "disabled" : ""} aria-label="이전 주">${ICON_L}</button>
        <b class="num">${hsDot(first)} ~ ${hsDot(last).slice(5)}</b>
        <button class="hsnav" data-wk="-1" ${HS.week === 0 ? "disabled" : ""} aria-label="다음 주">${ICON_R}</button>
      </div>
    </div>
    <div class="hsgrid">
      <section class="card hslist" aria-label="날짜 고르기">
        <h3><span><b class="hsno">1</b>확인할 날짜</span><span class="muted">하루 가장 짙은 예측 단계</span></h3>
        <ol>${days.map((y, i) => `<li><button data-day="${i}" aria-current="${i === HS.day}">
          <span><b>${hsLabel(y.d)}</b>${y.total ? `<small>제보한 주민 ${y.total}명</small>` : ""}</span>
          <span class="hslv">${dot(y.top)}${lvTxt(y.top)}</span></button></li>`).join("")}</ol>
      </section>
      <div class="hsright">
        <section class="card">
          <h3><span><b class="hsno">2</b>${hsLabel(x.d)} · ${esc(zoneName(zid))} 기록</span><span class="muted">예측 · 주민 제보</span></h3>
          <p>${!x.top ? "이날은 예보 기록이 없어요." : calm ? "이날은 하루 내내 냄새가 거의 없을 것으로 예측했어요." : `이날은 <b>${hsRange(pA, pB)}</b>에 냄새가 가장 짙을 것으로 예측했어요.`}${repTxt}</p>
          <div class="hssum">
            <div><span class="lbl">그날 가장 짙은 예측 단계</span><strong style="color:${x.top ? T[x.top] : "inherit"}">${dot(x.top)}${lvTxt(x.top)}</strong><small>${!x.top ? "예보 기록 없음" : calm ? "하루 내내 거의 없음" : `${hsRange(pA, pB)} 가장 짙음`}</small></div>
            <div><span class="lbl">그날 제보한 주민</span><strong>총 ${x.total}명${x.total ? ` <em>주로 ${esc(x.kind)}</em>` : ""}</strong><small>같은 사람이 여러 번 제보해도 1명으로 세요.</small></div>
          </div>
        </section>
        <section class="card hstable">
          <h3>시간대별 변화 <span class="muted">3시간씩 묶어 그 사이 가장 짙은 단계</span></h3>
          <table>
            <thead><tr><th>시간대</th><th>단계</th><th>제보한 주민</th></tr></thead>
            <tbody>${x.blocks.map(b => `<tr class="${isPeak(b) ? "peak" : b.lv == null ? "nodata" : ""}">
              <td>${hsRange(b.h, b.h + HS_BLOCK)}${isPeak(b) ? " <small>가장 짙음</small>" : ""}</td>
              <td><span class="hslv">${dot(b.lv)}${lvTxt(b.lv)}</span></td>
              <td>${b.lv == null && !b.people ? '<span class="num">-</span>' : `<span class="hsbar"><i style="width:${b.people / maxP * 100}%"></i></span><span class="num">${b.people}명</span>`}</td></tr>`).join("")}</tbody>
          </table>
          <p class="muted hsnote">단계는 그 시각에 가장 가까운 숨길 예보(예측)이고, 제보한 주민은 서로 다른 계정 수예요. 위치는 동까지만 보여 줘요.</p>
        </section>
      </div>
    </div>`;
  el.querySelectorAll("[data-day]").forEach(b => b.onclick = () => { HS.day = +b.dataset.day; renderHistory(); });
  el.querySelectorAll("[data-wk]").forEach(b => b.onclick = () => { HS.week = Math.max(0, Math.min(HS_WEEKS - 1, HS.week + +b.dataset.wk)); HS.day = 0; renderHistory(); });
}

// 관측 이력(screens/history.html): 지나간 날짜마다 그 동의 하루 단계와 제보한 주민 수를 날짜별로 본다.
// resident.js 보다 먼저 불러온다. S, D, F, WORD, KINDS, zoneName, esc 는 resident.js 에 있다.
//
// 지금은 가상 자료다. 날짜별 실제 관측·제보를 주는 API가 아직 없어서, 동과 날짜로 늘 같은 값을 만들어 쓴다.
// 서버 API가 생기면 hsDay() 만 바꾸면 된다. 제보는 건수가 아니라 서로 다른 사람 수로 센다.
const HS = { week: 0, day: 0, zone: null };
const HS_WEEKS = 4;          // 4주 전까지 본다
const HS_BLOCK = 3;          // 3시간씩 묶는다(하루 8칸)
const HS_DOW = ["일", "월", "화", "수", "목", "금", "토"];

// 동 + 날짜로 늘 같은 난수를 낸다(가상 자료가 새로 고칠 때마다 바뀌지 않게)
function hsRand(seed) {
  let h = 2166136261;
  for (const c of seed) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); }
  return () => { h ^= h << 13; h ^= h >>> 17; h ^= h << 5; return ((h >>> 0) % 10000) / 10000; };
}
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

// 그 동이 평소 얼마나 짙은지(예보 자료의 평균 단계). 산단 가까운 동이 더 짙게 나온다
const HS_BIAS = {};
function hsBias(zid) {
  if (HS_BIAS[zid] == null) {
    const t = D.timeline, v = t.map((_, i) => Math.min(5, Math.max(1, D.zoneLevels[key(t[i])][zid] ?? 1)));
    HS_BIAS[zid] = v.reduce((a, b) => a + b, 0) / v.length;
  }
  return HS_BIAS[zid];
}
// 하루 자료(가상): 3시간 칸마다 단계와 제보한 사람 수
function hsDay(zid, d) {
  const r = hsRand(`${zid}|${hsKey(d)}`);
  const base = 1.2 + (hsBias(zid) - 1) * 0.3 + (r() - 0.5) * 0.8;  // 평소 짙은 동일수록 조금 높게, 날마다 조금씩 다르게
  const eve = r() < 0.5 ? 1 + Math.floor(r() * 2.4) : 0;   // 저녁·밤에 짙어지는 날
  const morn = r() < 0.3 ? 1 : 0;                          // 아침에 조금 짙어지는 날
  const blocks = [];
  for (let h = 0; h < 24; h += HS_BLOCK) {
    const bump = h >= 18 ? eve : h >= 15 ? Math.floor(eve / 2) : h >= 6 && h < 9 ? morn : 0;
    const lv = Math.min(5, Math.max(1, Math.round(base + bump + (r() - 0.5) * 0.9)));
    const people = lv >= 4 ? 2 + Math.floor(r() * 4) : lv === 3 ? Math.floor(r() * 3) : r() < 0.15 ? 1 : 0;
    blocks.push({ h, lv, people });
  }
  const top = Math.max(...blocks.map(b => b.lv));
  const total = blocks.reduce((a, b) => a + b.people, 0);
  const kind = KINDS[Math.floor(r() * 4)][0];
  return { d, blocks, top, total, kind };
}

function renderHistory() {
  const el = $("hs");
  if (!el) return;
  if (HS.zone !== S.zone) { HS.zone = S.zone; HS.day = 0; }
  const zid = S.zone, start = 1 + HS.week * 7;   // 어제부터 거꾸로 7일
  const days = Array.from({ length: 7 }, (_, i) => hsDay(zid, hsDate(start + i)));
  const x = days[HS.day], maxP = Math.max(1, ...x.blocks.map(b => b.people));
  // 가장 짙은 칸: 단계가 가장 높은 칸들. 붙어 있으면 한 구간으로 읽는다
  const peaks = x.blocks.filter(b => b.lv === x.top);
  const run = [peaks[0]];
  for (const b of peaks.slice(1)) if (b.h === run[run.length - 1].h + HS_BLOCK) run.push(b); else break;
  const pA = run[0].h, pB = run[run.length - 1].h + HS_BLOCK, inPeak = run.reduce((a, b) => a + b.people, 0);
  const isPeak = b => b.h >= pA && b.h < pB;
  const dot = v => `<i class="hsdot" style="background:${F[v]}"></i>`;
  const lvTxt = v => `${v}단계 · ${WORD[v]}`;
  const name = zoneName(zid) + (isHome() ? " (우리 집)" : "");
  const first = hsDate(start + 6), last = hsDate(start);

  el.innerHTML = `
    <div class="hshead">
      <div>
        <h1>일자별 악취 관측 이력 <span class="vtag">가상 자료</span></h1>
        <p class="muted">지나간 날의 <b>하루 단계</b>와 <b>제보한 주민 수</b>를 날짜별로 확인해요.</p>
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
        <h3><span><b class="hsno">1</b>확인할 날짜</span><span class="muted">하루 가장 짙은 단계</span></h3>
        <ol>${days.map((y, i) => `<li><button data-day="${i}" aria-current="${i === HS.day}">
          <span><b>${hsLabel(y.d)}</b><small>제보한 주민 ${y.total}명</small></span>
          <span class="hslv">${dot(y.top)}${lvTxt(y.top)}</span></button></li>`).join("")}</ol>
      </section>
      <div class="hsright">
        <section class="card">
          <h3><span><b class="hsno">2</b>${hsLabel(x.d)} · ${esc(zoneName(zid))} 기록</span><span class="muted">가상 관측 · 가상 제보</span></h3>
          <p>이날은 <b>${hsRange(pA, pB)}</b>에 냄새가 가장 짙었어요.${x.total ? ` 제보한 주민 ${x.total}명 중 ${inPeak}명이 이 시간대에 제보했어요.` : " 이날 들어온 제보는 없어요."}</p>
          <div class="hssum">
            <div><span class="lbl">그날 가장 짙었던 단계</span><strong style="color:${T[x.top]}">${dot(x.top)}${lvTxt(x.top)}</strong><small>${hsRange(pA, pB)} 가장 짙음</small></div>
            <div><span class="lbl">그날 제보한 주민</span><strong>총 ${x.total}명${x.total ? ` <em>주로 ${esc(x.kind)}</em>` : ""}</strong><small>같은 사람이 여러 번 제보해도 1명으로 세요.</small></div>
          </div>
        </section>
        <section class="card hstable">
          <h3>시간대별 변화 <span class="muted">3시간씩 묶어 그 사이 가장 짙은 단계</span></h3>
          <table>
            <thead><tr><th>시간대</th><th>단계</th><th>제보한 주민</th></tr></thead>
            <tbody>${x.blocks.map(b => `<tr class="${isPeak(b) ? "peak" : ""}">
              <td>${hsRange(b.h, b.h + HS_BLOCK)}${isPeak(b) ? " <small>가장 짙음</small>" : ""}</td>
              <td><span class="hslv">${dot(b.lv)}${lvTxt(b.lv)}</span></td>
              <td><span class="hsbar"><i style="width:${b.people / maxP * 100}%"></i></span><span class="num">${b.people}명</span></td></tr>`).join("")}</tbody>
          </table>
          <p class="muted hsnote">화면 시험용 가상 자료예요. 실제 관측·제보 자료는 서버가 준비되면 연결해요. 위치는 동까지만 보여 줘요.</p>
        </section>
      </div>
    </div>`;
  el.querySelectorAll("[data-day]").forEach(b => b.onclick = () => { HS.day = +b.dataset.day; renderHistory(); });
  el.querySelectorAll("[data-wk]").forEach(b => b.onclick = () => { HS.week = Math.max(0, Math.min(HS_WEEKS - 1, HS.week + +b.dataset.wk)); HS.day = 0; renderHistory(); });
}

"""구청 "배출 변경 시뮬레이션" 화면의 비교 배치(prototype/screens/public-sim.html, prototype/sim3d.js)의 약속을 본다.

- 바꾸기 전(왼쪽)·바꾼 뒤(오른쪽) 3D 지도를 나란히 두고, 바로 아래(예전 현황 자리)에 「바꿔 보기」를 둔다 (2026-12-15 이찬영 요청)
- 「배출량 바꾸기 →」·「동별 표로 이동 →」은 왼쪽 칸에 열리고, 오른쪽 바꾼 뒤 지도는 늘 보인다.
- 두 지도는 한쪽을 움직이면 다른 쪽도 같이 움직인다. 지도 왼쪽 아래에 염색산단 둘레 작은 그림을 둔다.
- 「바꿔 보기」(2026-12-15 이찬영 요청): 배출량 바꾸기 · 동 고르기 작은 지도(옆에 「동별 표로 이동 →」) | 바람 | 「동별 시간별 단계」 그래프 · 재생.
  넓은 화면은 가로 세 칸이고 지도 높이를 화면 높이에 맞춰 두 지도와 한 화면에 들어온다.
  바람은 「직접 고르기」가 기본(앞)이고 풍향·풍속을 늘 펼쳐 둔다. 고른 동 한 줄 글은 두지 않는다.
- 「동별 시간별 단계」는 주민 시간별 예측 그래프처럼 그린다: 「현재」 세로줄, 지난 시각은 옅게, 보는 시각은 고리와 말풍선,
  마우스를 올리면 그 시각 말풍선. 바꾸기 전·바꾼 뒤 단계가 다르면 빈 점을 따로 찍고, 같으면 한 점에 겉선을 굵게 긋는다.
- 그래프 위 요약에 적는 숫자(가장 높은 단계, 3단계 이상 동·시간)를 node 로 돌려 본다.
  이 숫자는 계산한 동 단계를 세기만 한다(새로 계산하지 않는다).
실행: .venv/bin/python -m unittest discover -s tests
"""
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIM = (ROOT / "prototype" / "screens" / "public-sim.html").read_text(encoding="utf-8")
JS3D = (ROOT / "prototype" / "sim3d.js").read_text(encoding="utf-8")
NODE = shutil.which("node") or next((p for p in [os.path.expanduser("~/.local/node/bin/node")] if os.path.exists(p)), None)


def load(path: Path) -> dict:
    t = path.read_text(encoding="utf-8")
    return json.loads(t[t.index("{"):t.rindex("}") + 1])


def numbers(body: str):
    """화면의 현황 숫자(그래프 위 요약) 부분만 꺼내 node 로 돌린다."""
    part = SIM[SIM.index("// ---- 현황 숫자 ("):SIM.index("// ---- 현황 숫자 끝 ----")]
    r = subprocess.run([NODE, "-e", part + body], capture_output=True, text=True)
    if r.returncode:
        raise AssertionError(r.stderr[-2000:])
    return json.loads(r.stdout)


# 동 5곳 × 시각 3개. 0 은 화면에서 1(냄새 거의 없음)로 센다
SAMPLE = """
const names = ["가동", "나동", "다동", "라동", "마동"];
const B = [{ zl: [5, 3, 1, 0, 3] }, { zl: [4, 3, 1, 1, 2] }, { zl: [3, 2, 1, 1, 2] }];
const A = [{ zl: [3, 3, 1, 0, 3] }, { zl: [3, 3, 2, 1, 2] }, { zl: [3, 2, 1, 1, 3] }];
"""


@unittest.skipUnless(NODE, "node 가 없어 현황 숫자 확인을 건너뛴다")
class NumbersTest(unittest.TestCase):
    def test_peak_is_the_highest_level_over_shown_hours(self):
        """그래프 위 요약의 '가장 높은 단계': 보는 시각 가운데 가장 높은 단계."""
        out = numbers(SAMPLE + "console.log(JSON.stringify([names.map((_, i) => peakOf(B, i)), names.map((_, i) => peakOf(A, i))]))")
        self.assertEqual(out, [[5, 3, 1, 1, 3], [3, 3, 2, 1, 3]])

    def test_strip_summary_counts_zone_hours(self):
        """시간 띠 요약: 3단계 이상인 동·시간 수(전 → 후), 어느 시각에든 낮아지는 동과 높아지는 동."""
        out = numbers(SAMPLE + "console.log(JSON.stringify(stripSum(B, A)))")
        self.assertEqual(out, {"b": 6, "a": 7, "down": [0], "up": [2, 4]})

    def test_strip_summary_edge_cases(self):
        """한 동이 어느 시각엔 낮아지고 다른 시각엔 높아지면 양쪽에 다 센다. 0 → 1 은 둘 다 '거의 없음'이라 달라진 것으로 세지 않는다."""
        out = numbers("""
console.log(JSON.stringify([stripSum([{ zl: [3] }, { zl: [2] }], [{ zl: [2] }, { zl: [3] }]), stripSum([{ zl: [0] }], [{ zl: [1] }]), stripSum([], [])]))""")
        self.assertEqual(out[0], {"b": 1, "a": 1, "down": [0], "up": [0]})
        self.assertEqual(out[1], {"b": 0, "a": 0, "down": [], "up": []})
        self.assertEqual(out[2], {"b": 0, "a": 0, "down": [], "up": []})

    def test_same_scenario_changes_nothing(self):
        """바꾼 것이 없으면(전 = 후) 낮아지는·높아지는 동이 없고 동·시간 수가 같다."""
        out = numbers(SAMPLE + "console.log(JSON.stringify(stripSum(B, B)))")
        self.assertEqual(out, {"b": 6, "a": 6, "down": [], "up": []})

    def test_inset_box_holds_every_dye_source(self):
        """왼쪽 아래 작은 그림(염색산단 둘레): 염색산단 신고 악취배출업소 자리를 모두 담는 정사각형이고, 계산 범위 안이다."""
        D = load(ROOT / "prototype" / "data" / "data.js")
        m = D["meta"]
        out = numbers(f"console.log(JSON.stringify(boxOf({json.dumps(D['sources'])}, 300)))")
        self.assertAlmostEqual(out["x1"] - out["x0"], out["y1"] - out["y0"])
        for x, y, *_ in D["sources"]:
            self.assertTrue(out["x0"] + 299 <= x <= out["x1"] - 299 and out["y0"] + 299 <= y <= out["y1"] - 299, (x, y))
        self.assertGreaterEqual(out["x0"], m["x0"])
        self.assertGreaterEqual(out["y0"], m["y0"])
        self.assertLessEqual(out["x1"], m["x0"] + m["nx"] * m["res"])
        self.assertLessEqual(out["y1"], m["y0"] + m["ny"] * m["res"])
        self.assertIn('const DYE = { ...boxOf(D.sources, 300), title: "염색산단 둘레" };', SIM)


class LayoutTest(unittest.TestCase):
    def test_two_maps_then_controls_then_chart(self):
        """지도 한 칸(「변경 전 | 변경 후」 탭, 두 지도를 겹쳐 두고 고른 쪽만 보인다, 2026-12-16 윤가언 요청) → 바로 아래 「시뮬레이션」: 왼쪽은 배출량 · 동 고르기 작은 지도(옆에 동별 표 단추) | 바람, 오른쪽은 동별 시간별 단계 그래프와 재생.
        그래프는 따로 카드를 두지 않고 「바꿔 보기」 안 오른쪽에 둔다(2026-12-15 이찬영 요청)."""
        order = ['id="paneEdit"', 'id="paneTbl"', 'id="mapTab"', 'id="map_before"', 'id="map_after"', 'class="card ctl"', 'class="ctlL"', 'id="dongMap"',
                 'id="toEdit"', 'id="toTbl"', 'id="windMode"', 'class="ctlR"', 'id="dongTitle"', 'id="play"', 'id="chart"']
        at = [SIM.index(w) for w in order]
        self.assertEqual(at, sorted(at))
        self.assertNotIn('class="card dong"', SIM)
        self.assertIn('const MAPS = ["before", "after"].map(mode =>', SIM)
        self.assertIn('title: after ? "변경 후" : "변경 전",', SIM)  # 지도 왼쪽 위 표
        self.assertIn('<button data-v="before" aria-pressed="false">변경 전</button><button data-v="after" aria-pressed="true">변경 후</button>', SIM)
        self.assertIn(".mapstack > .mapwrap { grid-area: 1 / 1; transition: opacity .2s; }", SIM)
        self.assertIn(".mapstack > .mapwrap.off { opacity: 0; pointer-events: none; }", SIM)
        self.assertIn('if (picking) setShow("after");', SIM)  # 배출원 자리는 변경 후 지도에서 고른다
        self.assertIn(".ov3.after .t { background: var(--up); }", SIM)
    def test_no_summary_under_maps_and_no_selected_dong_line(self):
        """지도 아래 현황(바꾸기 전 현황·바꾼 뒤 현황)과 맨 위 고른 동 한 줄 글은 뺐다(2026-12-15 이찬영 요청). 그래프 위 요약 글과 점 설명도 뺐다(2026-12-16 윤가언 요청)."""
        for w in ('id="sumBefore"', 'id="sumAfter"', 'id="chgText"', "renderSums", "function sumAt", "function topZones", "TOPN",
                  'id="selNote"', "renderSel", "고르기 풀기", "현황의 동 카드", ".zc", 'id="tsum"', 'class="dleg"', "아직 바꾼 것이 없어요", "동마다 가장 높은 단계</small>", 'class="mleg"'):
            self.assertNotIn(w, SIM)
        self.assertIn('[1, 2, 3, 4, 5].map(l => `<span><i style="background:var(--l${l})"></i><b>${l}</b>${WORD[l]}</span>`)', SIM)  # 단계 색 띠

    def test_left_pane_opens_edit_panel_or_dong_table(self):
        """「배출량 바꾸기 →」·「동별 표로 이동 →」은 왼쪽 칸에 열리고 「닫기」로 지도 한 칸으로 돌아온다. 오른쪽 지도는 그대로다."""
        self.assertIn('id="toEdit" aria-controls="paneEdit" aria-expanded="false">배출량 변경</button>', SIM)
        # 「배출량 바꾸기 →」는 「바꿔 보기」 왼쪽 위, 「동별 표로 이동 →」은 동 고르기 작은 지도 옆(2026-12-15 이찬영 요청)
        ctl = SIM[SIM.index('<section class="card ctl"'):SIM.index('</main>')]
        self.assertIn('id="toEdit"', ctl)
        drow = ctl[ctl.index('<div class="crow drow">'):ctl.index('id="windMode"')]
        self.assertIn('id="dongMap"', drow)
        self.assertIn('<div class="scale" id="scale"></div>', drow)  # 작은 지도 옆 세로 단계 색(배치 후보 A, 2026-12-16 윤가언 확인)
        self.assertIn('<button class="btn line small" id="toTbl" aria-controls="paneTbl" aria-expanded="false">동별 상세 보기</button></div>', ctl)
        self.assertIn('$("toEdit").onclick = () => setLeft("edit");', SIM)
        self.assertIn('$("toTbl").onclick = () => setLeft("table");', SIM)
        self.assertIn('$("editClose").onclick = () => { setLeft("map"); $("toEdit").focus(); };', SIM)
        self.assertIn('$("tblClose").onclick = () => { setLeft("map"); $("toTbl").focus(); };', SIM)
        side = SIM[SIM.index('<section class="card side" id="side" hidden>'):SIM.index('<section class="card" aria-label="지도">')]
        self.assertIn('$("side").hidden = p === "map"; $("cmp").classList.toggle("one", p === "map");', SIM)
        for w in ('id="paneEdit"', 'id="paneTbl"', 'id="siteTbl"', 'id="tbl"'):
            self.assertIn(w, side)
        self.assertNotIn('id="map_after"', side)
    def test_hidden_before_map_rests(self):
        """탭에서 가려진 쪽 3D 는 쉬고(그리지 않는다), 다시 보일 때 보던 지도와 같은 자리로 맞춘다."""
        self.assertIn('if (m.mode === show) drawView(m, resOf(m), t);', SIM)
        self.assertIn('if (from.v3) from.v3.pause();', SIM)
        self.assertIn('if (to.v3) { if (from.v3) to.v3.setView(from.v3.getView()); to.v3.resume(); }', SIM)
        self.assertIn('if (m.mode !== show) m.v3.pause(); else m.v3.resume();', SIM)

    def test_edit_panel_rows(self):
        """배출량 바꾸기: 한 줄에 배출원 · 조업 시간 · 조업 중 배출량 · 옮기기(넓은 구역은 옮기지 않는다). 바꾼 줄과 바꾼 수를 알려 준다."""
        self.assertIn("<span>배출원 ${SITES.length}곳</span><span>조업 시간</span><span>조업 중 배출량</span>", SIM)
        self.assertIn('<span class="dash">넓은 구역</span>', SIM)
        self.assertIn(".erow.changed { background: var(--up-soft); }", SIM)
        self.assertIn('$("editCnt").textContent = n ? `${n}곳 바꿈` : "";', SIM)
        self.assertIn('id="resetBtn">초기화</button>', SIM)
        self.assertIn(".cmp > .side > .pane { position: absolute; inset: 12px; overflow: auto; }", SIM)  # 옆 지도 칸과 같은 높이, 안에서 내려 본다
        self.assertIn(".erow .nm { word-break: keep-all; }", SIM)
        self.assertIn("+ 지도에서 새 배출원 놓기", SIM)
        self.assertIn("조업 시간을 줄이면 '조업 밖' 배출량 칸이 나와요.", SIM)
        self.assertIn('<div class="c-off"${always(o) ? " hidden" : ""}>', SIM)  # 하루 내내 조업이면 조업 밖 칸을 숨긴다

    def test_controls_under_maps_fit_one_screen(self):
        """넓은 화면: 「바꿔 보기」는 가로 세 칸(배출량·동 | 바람 | 그래프)이고, 지도 높이를 화면 높이에 맞춰(4:3 이하, 300px 이상)
        두 지도와 「바꿔 보기」가 한 화면에 들어온다(2026-12-15 이찬영 요청). 줄 이름은 칸 위, 좁은 화면은 줄마다 왼쪽에 둔다.
        그래프는 왼쪽 칸 높이에 맞춰 남는 만큼 커진다(카드를 늘리지 않는다)."""
        self.assertIn(".cmp > .card { padding: 12px; container-type: inline-size; }", SIM)
        self.assertIn("@media (min-width: 1101px) { .mapwrap { aspect-ratio: auto; height: min(75cqw, max(300px, calc(100dvh - 530px))); } }", SIM)
        self.assertIn(".ctl { display: grid; grid-template-columns: minmax(190px, 1fr) calc(var(--wcol) + 33px) minmax(0, 2fr); }", SIM)
        self.assertIn(".ctlL { grid-column: 1 / 3; display: grid; grid-template-columns: subgrid; grid-template-rows: auto 1fr auto; }", SIM)
        self.assertIn(".ctlL .crow .cl { display: block; margin-bottom: 6px; }", SIM)
        self.assertIn(".ctlR { margin: 0; padding: 0 0 0 16px; border-top: 0; border-left: 1px solid var(--line); }", SIM)
        self.assertIn("align-items: baseline;", SIM[SIM.index("  .crow {"):SIM.index("\n", SIM.index("  .crow {"))])  # 좁은 화면: 첫 줄 글자 기준선
        self.assertIn('<div class="dhead"><h2 id="ctlTitle">시뮬레이션', SIM)
        self.assertIn(".chart { position: relative; height: 220px;", SIM)
        self.assertIn("@media (min-width: 1101px) { .ctlR .chart { flex: 1 1 auto; height: auto; min-height: 150px; } }", SIM)
        self.assertIn("H0 = Math.max(140, Math.floor(box.clientHeight))", SIM)
        self.assertIn("if (c.clientWidth !== chartW || c.clientHeight !== chartH) renderChart();", SIM)
    def test_narrow_screen_stacks(self):
        """좁은 화면은 두 지도를 한 줄로 쌓고, 「바꿔 보기」는 배출량 · 동 · 바람 한 줄씩, 그래프는 그 아래."""
        self.assertIn("@media (max-width: 1100px) { .cmp { grid-template-columns: 1fr; } }", SIM)
        self.assertIn(".ctlL .ccol { display: contents; }", SIM)
        self.assertIn(".ctlR { display: flex; flex-direction: column; min-width: 0; margin-top: 6px; padding-top: 12px; border-top: 1px solid var(--line); }", SIM)
        for w in ("ctlrow", 'id="strip"', 'id="hourNow"', "cgrid"):  # 예전 두 카드 줄 · 시간 띠 · 시각 줄 · 세 칸 틀
            self.assertNotIn(w, SIM)
    def test_dong_chart_shows_before_and_after_per_hour(self):
        """동별 시간별 단계 그래프: 단계마다 가로줄, 시각마다 바꾼 뒤(찬 점). 바꾸기 전 단계가 다르면 빈 점을 따로 찍고,
        같으면 점이 겹치므로 한 점에 겉선을 굵게 긋는다. 동을 고르지 않으면 동마다 가장 높은 단계를 쓴다."""
        self.assertIn("const seriesOf = (R, z) => R.map(r => (z == null ? Math.max(...r.zl.map(disp)) : disp(r.zl[z])));", SIM)
        self.assertIn('if (a[i] !== b[i]) s += `<circle cx="${x}" cy="${f1(Y(b[i]))}" r="${f1(r - 0.8)}" style="fill:#fff;stroke:${lc(b[i])};stroke-width:2.4"${op}></circle>`;', SIM)
        self.assertIn('`<circle cx="${x}" cy="${f1(Y(a[i]))}" r="${f1(r)}" style="fill:${lc(a[i])};stroke:var(--ink);stroke-width:1.8"${op}></circle>`', SIM)
    def test_dong_picker_is_small_map(self):
        """동 고르기는 주민 첫 화면 동네 지도처럼 서비스 동 작은 지도다(2026-12-15 이찬영 요청). 보는 시각의 바꾼 뒤 단계 색으로 칠하고,
        누르면 그 동을 고른다(다시 누르면 전체). 고른 동은 굵은 테두리와 이름. 드롭다운·동 단추는 쓰지 않는다."""
        ctl = SIM[SIM.index('<section class="card ctl"'):SIM.index('</main>')]
        self.assertIn('<div class="mmap" id="dongMap" title="동을 누르면 골라요. 다시 누르면 전체로 돌아가요"></div>', ctl)
        self.assertIn('<p class="dname" id="dongName"></p>', ctl)
        self.assertNotIn("<select", ctl)
        for w in ("dongSel", 'id="dongPick"', "dchips"):
            self.assertNotIn(w, SIM)
        self.assertIn("const zl = AFTER[sel].zl.map(disp), head = HOURS[sel].head", SIM)
        self.assertIn('style="fill:var(--l${zl[i]})"', SIM)
        self.assertIn(".mmap path.sel { stroke: var(--ink); stroke-width: 2.4; }", SIM)
        self.assertIn("const order = ZONES.map((_, i) => i).sort((p, q) => (p === selZ) - (q === selZ));", SIM)  # 고른 동 테두리가 가려지지 않게
        self.assertIn("ZONES[i].name} · ${head} 바꾼 뒤 ${zl[i]}단계 ${WORD[zl[i]]}</title>", SIM)

    @unittest.skipUnless(NODE, "node 가 없어 작은 지도 모양 확인을 건너뛴다")
    def test_small_map_is_north_up_with_holes(self):
        """작은 지도는 북쪽이 위(y 를 뒤집는다)이고, 동 안의 구멍(holes)과 떨어진 조각(more)도 그린다."""
        part = SIM[SIM.index("const MM = (() => {"):SIM.index("function renderDongMap()")]
        js = ("const ZONES = [{ poly: [[0, 0], [100, 0], [100, 100]], holes: [[[10, 10], [20, 10], [20, 20]]] },"
              " { poly: [[200, 50], [300, 50], [300, 150]], more: [[[400, 0], [410, 0], [410, 10]]] }];\n" + part +
              "console.log(JSON.stringify({ a: mmXY([0, 0]), b: mmXY([100, 100]), d0: MM_D[0].split('M').length - 1, d1: MM_D[1].split('M').length - 1 }));")
        r = subprocess.run([NODE, "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        out = json.loads(r.stdout)
        self.assertEqual(out["a"], [90, 240])   # 남쪽(y 작음)이 아래
        self.assertEqual(out["b"], [190, 140])  # 북쪽(y 큼)이 위
        self.assertEqual((out["d0"], out["d1"]), (2, 2))
    def test_chart_axis_every_six_hours(self):
        """그래프 가로축 글자는 6시간마다(0·6·12·18시)와 지금 시각(굵게)만 적는다(2026-12-15 이찬영 요청).
        지금 시각 가까이(2칸 안)의 6시간 글자는 겹치지 않게 뺀다."""
        self.assertIn('const axisOf = (hours, ni) => hours.map((t, i) => (i === ni || (t.head !== "지금" && t.hour % 6 === 0 && Math.abs(i - ni) > 2) ? i : -1)).filter(i => i >= 0);', SIM)
        self.assertIn('font-weight:${i === ni ? 800 : 500};fill:${i === ni ? "var(--ink)" : "var(--sub)"}">${HOURS[i].hour}시</text>`;', SIM)
        self.assertNotIn("i % every", SIM)
    def test_chart_axis_ticks_run(self):
        """고른 바람(0~23시, 지금 21시·19시)과 기상청 바람(지금 + 시각) 모두 6시간마다와 지금 시각에 글자를 적는다."""
        if not NODE:
            self.skipTest("node 가 없어 가로축 글자 확인을 건너뛴다")
        src = SIM[SIM.index("const axisOf = "):SIM.index("\n", SIM.index("const axisOf = "))]
        js = src + "\nconst day = Array.from({ length: 24 }, (_, h) => ({ hour: h, head: `${h}시` }));" \
             "\nconst fc = [{ hour: 19, head: '지금' }].concat(Array.from({ length: 19 }, (_, k) => { const h = (20 + k) % 24; return { hour: h, head: `${h}시` }; }));" \
             "\nconst lab = (H, ni) => axisOf(H, ni).map(i => H[i].hour + '시');" \
             "\nconsole.log(JSON.stringify([lab(day, 21), lab(day, 19), lab(fc, 0)]));"
        r = subprocess.run([NODE, "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertEqual(json.loads(r.stdout), [["0시", "6시", "12시", "18시", "21시"], ["0시", "6시", "12시", "19시"], ["19시", "0시", "6시", "12시"]])

    def test_chart_like_resident_hourly_chart(self):
        """주민 시간별 예측 그래프(영상)처럼: 「현재」 세로줄(기울인 글자), 지난 시각은 옅게, 보는 시각은 점 둘레 고리와 위 말풍선.
        마우스를 올리면 그 시각을 회색 띠와 말풍선으로 미리 보여 준다(2026-12-15 이찬영 요청)."""
        self.assertIn('const nowIdx = () => (W.mode === "fcst" && live ? 0 : HOURS.findIndex(t => t.hour === nowHour()));', SIM)
        self.assertIn('font-size:11px;font-style:italic;font-weight:700;fill:var(--ink)">현재</text>`;', SIM)
        self.assertIn("op = ni > 0 && i < ni ? ' opacity=\".45\"' : \"\"", SIM)
        self.assertIn('const kx = X(k), tip = `${k === ni ? "지금 " : ""}${HOURS[k].hour}시 · ${b[k] === a[k] ? "" : `${b[k]} → `}${a[k]}단계 ${WORD[a[k]]}`;', SIM)
        self.assertIn('r="${f1(R0 * 1.25 + 4)}" style="fill:none;stroke:var(--ink);stroke-width:2"', SIM)  # 보는 시각 고리
        self.assertIn("if (k === hovH) s += `<rect x=", SIM)  # 말풍선은 마우스를 올렸을 때만(2026-12-16 윤가언 요청)
        self.assertIn('$("chart").addEventListener("pointermove", e => { const c = e.target.closest("[data-h]"), h = c ? +c.dataset.h : null; if (h !== hovH) { hovH = h; renderChart(); } });', SIM)
        self.assertIn('$("chart").addEventListener("pointerleave", () => { if (hovH != null) { hovH = null; renderChart(); } });', SIM)
        self.assertIn('style="fill:#eef0f3"', SIM)  # 마우스를 올린 시각 띠
        self.assertIn("tipCtx.measureText(s).width", SIM)  # 말풍선 너비는 글자를 재서 맞춘다

    def test_play_sits_with_the_chart(self):
        """재생은 「동별 시간별 단계」 제목 줄 오른쪽에 둔다(2026-12-15 이찬영 요청). 보는 시각은 그래프 말풍선과 화면 제목 줄에 나온다."""
        self.assertIn('<div class="dhead"><h2 id="dongTitle">동별 시간별 단계 <span class="tag virt">가정</span></h2><button class="btn ghost small" id="play">▶ 재생</button></div>', SIM)
    def test_chart_picks_the_hour(self):
        """그래프의 시각 칸을 누르거나 좌우 화살표 글쇠로 두 지도가 볼 시각을 고른다. 재생을 멈춘다."""
        self.assertIn('$("chart").addEventListener("click", e => { const c = e.target.closest("[data-h]"); if (c) { stopPlay(); sel = +c.dataset.h; drawAll(); } });', SIM)
        self.assertIn('id="chart" tabindex="0" role="slider" aria-label="시각 고르기(그래프)"', SIM)
        self.assertIn('box.setAttribute("aria-valuenow", sel);', SIM)

    def test_dong_select_syncs_with_maps_and_table(self):
        """「바꿔 보기」의 동 고르기 작은 지도는 3D 지도·동별 표·그래프와 같은 동을 고른다. 작은 지도로 고를 때는 다가가지 않고 테두리만 긋는다."""
        self.assertIn('$("dongMap").addEventListener("click", e => { const p = e.target.closest("path[data-z]"); if (p) setSel(+p.dataset.z, true, false); });', SIM)
        setsel = SIM[SIM.index("function setSel("):SIM.index("\n}", SIM.index("function setSel("))]
        self.assertIn("renderDongMap();", setsel)
        self.assertIn("selZ = i === selZ ? null : i;", setsel)  # 고른 동을 다시 누르면 전체
        self.assertIn("MAPS.forEach(m => { if (m.v3) m.v3.selectZone(selZ, fly && m.mode === show); });", SIM)
    def test_no_notes_under_the_cards(self):
        """제목은 「시뮬레이션」만 두고, 맨 아래 가정 안내 띠와 「지도와 계산 설명」은 두지 않는다(2026-12-16 윤가언 요청). 가정 표시는 칸 제목 옆에 남는다."""
        self.assertIn('<div class="titlerow"><h1>시뮬레이션</h1></div>', SIM)
        for w in ('class="footnote"', '지도와 계산 설명</h2>', 'id="sub"', 'id="legend3"', 'id="foot"'):
            self.assertNotIn(w, SIM)
        self.assertIn('시뮬레이션 <span class="tag virt">가정</span>', SIM)


class TwoMapsTest(unittest.TestCase):
    def test_maps_move_together(self):
        """한쪽 지도를 끌거나 확대하면 다른 쪽도 같은 자리로 맞춘다. 받은 자리는 되돌려 알리지 않아 서로 주고받으며 돌지 않는다."""
        self.assertIn("a.v3.onView(v => b.v3.setView(v)); b.v3.onView(v => a.v3.setView(v));", SIM)
        self.assertIn("onView(cb) { viewCb = cb; },", JS3D)
        self.assertIn("show, home, pickAt, selectZone, setView, getView, setPicking,", JS3D)
        setv = JS3D[JS3D.index("function setView(v) {"):JS3D.index("// ---- 작은 그림(inset)")]
        self.assertIn("camera.position.copy(v.p); controls.target.copy(v.t); controls.update();", setv)
        self.assertIn("vP.copy(camera.position); vT.copy(controls.target);", setv)
        self.assertNotIn("viewCb(", setv)
        self.assertIn("vP.copy(camera.position); vT.copy(controls.target); viewCb(getView());", JS3D)

    def test_inset_draws_the_same_scene_from_above(self):
        """작은 그림은 같은 장면(같은 칸 단계 색)을 바로 위에서 북쪽이 위로 오게 한 번 더 그린 것이다. 따로 계산하지 않는다."""
        self.assertIn("inset: DYE", SIM)
        self.assertIn("new THREE.OrthographicCamera(-hw, hw, hh, -hh, 10, 30000)", JS3D)
        self.assertIn("inCam.up.set(0, 0, -1);", JS3D)                      # 북쪽이 위
        self.assertIn("renderer.render(scene, inCam);", JS3D)               # 큰 지도와 같은 장면
        self.assertIn("if (inCam && inDirty) { inDirty = false; drawInset(); }", JS3D)  # 바뀔 때만 다시 그린다
        self.assertLess(JS3D.index("drawInset(); }"), JS3D.index("renderer.render(scene, camera);"))  # 큰 지도를 그리기 바로 앞

    def test_outer_basemap_fills_the_frame(self):
        """계산 범위 밖 둘레는 첫 화면과 같은 대구 지도 그림(/data/context.webp)을 평평하게 깔아 칸을 채운다(2026-12-15 이찬영 요청).
        보여 주기만 하고 계산에는 쓰지 않는다. 그림을 받지 못하면 둘레 없이 그린다. 출처를 적던 맨 아래 설명은 뺐다(2026-12-16 윤가언 요청)."""
        self.assertIn('im.src = "/data/context.webp";', JS3D)
        self.assertIn("const CONTEXT_L = 28000", JS3D)
        self.assertIn("fShape.holes.push(", JS3D)  # 계산 범위(칸) 자리는 비우고 그 둘레만
        self.assertIn("if (!im) return;", JS3D)
        self.assertTrue((ROOT / "prototype" / "data" / "context.webp").exists())

    def test_compass_shows_wind_speed(self):
        """지도 왼쪽 위 나침반 아래에 그 시각 풍속을 적는다(잔잔한 시각은 실제 풍속)."""
        self.assertIn("spd: `${cf ? t.ws : t.speed} m/s`", SIM)
        self.assertIn('wsMark.textContent = f.spd || "";', JS3D)

    def test_map_box_never_scrolls_inside(self):
        """가장자리에 걸친 동 이름표가 지도 칸을 안쪽에서 밀어 올리지 않게, 지도 칸은 잘라 내기만 한다(overflow: clip)."""
        for sel in (".mapwrap {", ".v3 {"):
            rule = SIM[SIM.index("  " + sel):]
            self.assertIn("overflow: hidden; overflow: clip;", rule[:rule.index("}")])

    def test_labels_keep_clear_of_overlays(self):
        """동 이름표는 왼쪽 위 표·나침반, 왼쪽 아래 작은 그림, 아래쪽 설명 글과 「처음 보기」를 피해 놓고, 지도 칸 밖으로 나가지 않는다."""
        self.assertIn("RESV = [ov3, cmpEl, inBox, scEl, homeEl].filter(Boolean)", JS3D)
        self.assertIn("boxes = RESV.slice();", JS3D)


@unittest.skipUnless(NODE, "node 가 없어 이름 확인을 건너뛴다")
class NameTagTest(unittest.TestCase):
    def test_number_ended_names_get_a_dot_before_figures(self):
        """숫자로 끝나는 배출원 이름 뒤에 %나 시각을 바로 붙이면 '하수 처리 시설 1 0%'가 10%로 읽힌다. 가운뎃점을 넣는다."""
        part = SIM[SIM.index("const shortName = s =>"):SIM.index("\n", SIM.index("const tagName = s =>"))]
        labels = ["하수 처리 시설 1 · 비산7동", "음식물 처리 시설 · 상중이동", "염색산단 신고 악취배출업소 70곳", "제3산단(산단 안에 고르게 둔 가정)"]
        body = part + "\nconsole.log(JSON.stringify(" + json.dumps(labels, ensure_ascii=False) + ".map(label => tagName({ label }))));"
        r = subprocess.run([NODE, "-e", body], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertEqual(json.loads(r.stdout), ["하수 처리 시설 1 ·", "음식물 처리 시설", "염색산단", "제3산단"])
        self.assertIn("const name = tagName(s);", SIM)  # 바꾼 뒤 현황 글
        self.assertIn("txt: `${tagName(s)} ${Math.round(f[j] * 100)}%`", SIM)  # 지도 위 주황 글자


class WindPickerTest(unittest.TestCase):
    def test_wind_picker_always_open_in_card(self):
        """바람: 「직접 고르기 | 예보 바람」 아래에 풍향·풍속을 늘 펼쳐 둔다(작은 창을 쓰지 않는다, 2026-12-15 이찬영 요청)."""
        self.assertIn('[["fixed", "직접 고르기"], ["fcst", "예보 바람"]]', SIM)
        ctl = SIM[SIM.index('<section class="card ctl"'):SIM.index('</main>')]
        box = ctl[ctl.index('<div class="wbox" id="windBox" role="group" aria-label="바람 직접 고르기"'):ctl.index('id="windNote"')]
        for w in ('id="dir"', 'id="speed"'):
            self.assertIn(w, box)
        for w in ('id="windPop"', 'id="windClose"', "closePop(", 'class="pop"', "WSEL"):
            self.assertNotIn(w, SIM)

    def test_wind_note_while_loading(self):
        """기상청 바람을 불러오는 동안은 '불러오고 있어요', 못 불러온 것이 정해진 뒤에만 '불러오지 못했어요'라고 적는다."""
        self.assertIn(': !live ? (ready ? "기상청 바람을 불러오지 못했어요." : "기상청 바람을 불러오고 있어요.") : "";', SIM)
    def test_picking_direction_or_speed_switches_to_fixed_wind(self):
        """예보 바람을 볼 때는 풍향·풍속을 고르지 않은 것으로 옅게 그리고, 누르면 직접 고른 바람으로 바꿔 다시 계산한다."""
        self.assertIn('$("windBox").classList.toggle("idle", !fixed);', SIM)
        self.assertIn('aria-pressed="${fixed && d === W.dir}"', SIM)
        self.assertIn('aria-pressed="${fixed && v === W.speed}"', SIM)
        self.assertIn('setMode("fixed"); wPicked = true; W.dir = +b.dataset.v; renderWind(); later();', SIM)
        self.assertIn('setMode("fixed"); wPicked = true; W.speed = +b.dataset.v; renderWind(); later();', SIM)
        self.assertIn('title="누르면 직접 고른 바람으로 봐요"', SIM)

    def test_wind_direction_and_speed_side_by_side(self):
        """카드가 너무 길지 않게 풍향(3×3)과 풍속(세 줄)을 나란히, 줄 높이를 맞춰 둔다(2026-12-15 이찬영: 세로가 너무 높음).
        「직접 고르기 | 예보 바람」은 둘을 합친 너비(140 + 10 + 92 = 242px)에 맞춘다. 칸이 좁아 풍속이 아래로 내려가면 한 줄로 놓는다."""
        self.assertIn(".ctl { --wcol: 242px; }", SIM)
        self.assertIn("#windMode { display: flex; width: 100%; max-width: var(--wcol); }", SIM)
        self.assertIn(".wbox .compass { display: block; position: relative; width: 164px; height: 164px; margin: 0 auto; }", SIM)  # 풍향은 둥근 나침반(2026-12-16 윤가언 확인)
        self.assertIn('<g transform="rotate(${W.dir + 180})">', SIM)  # 가운데 화살표는 바람이 불어 가는 쪽
        self.assertIn("#speed { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); grid-auto-rows: 28px; gap: 4px; }", SIM)  # 풍속 넷을 2×2 로(넷째가 잘리지 않게)
        self.assertNotIn("바람이 불어오는 쪽", SIM)
        self.assertIn('<div class="field fdir"><b>풍향', SIM)
        self.assertIn('<div class="field fspd"><b>풍속</b><div id="speed"></div></div>', SIM)

    def test_fixed_wind_is_the_default(self):
        """바람은 「직접 고르기」가 기본이다(2026-12-15 이찬영 요청). 처음 값은 기상청 지금 바람(실측)이고, 담당자가 고른 값은 덮지 않는다.
        직접 고른 바람(0~23시)은 지금 시각부터 본다."""
        self.assertIn('W = { mode: "fixed", dir: 315, speed: 1 }, wPicked = false', SIM)
        self.assertIn("if (!wPicked) { W.dir = d.timeline[0].dir; W.speed = d.timeline[0].speed; }", SIM)
        self.assertIn('if (W.mode === "fixed") sel = nowHour();', SIM)
        self.assertIn('function setMode(m) { if (W.mode !== m) { W.mode = m; sel = m === "fixed" ? nowHour() : 0; } }', SIM)
        self.assertIn('timeZone: "Asia/Seoul"', SIM)
        self.assertNotIn("처음 값은 지금 바람", SIM)  # 직접 고른 바람의 설명 글은 뺐다(2026-12-16 윤가언 요청)

    def test_forecast_wind_keeps_source(self):
        self.assertIn("출처: 기상청", SIM)


if __name__ == "__main__":
    unittest.main()

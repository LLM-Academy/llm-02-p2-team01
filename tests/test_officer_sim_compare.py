"""구청 "배출 변경 시뮬레이션" 화면의 비교 배치(prototype/screens/public-sim.html, prototype/sim3d.js)의 약속을 본다.

- 바꾸기 전(왼쪽)·바꾼 뒤(오른쪽) 3D 지도를 나란히 두고, 지도마다 아래에 현황을 둔다 (2026-12-15 이찬영 요청)
- 「배출량 바꾸기 →」·「동별 표로 이동 →」은 왼쪽 칸에 열리고, 오른쪽 바꾼 뒤 지도는 늘 보인다.
- 두 지도는 한쪽을 움직이면 다른 쪽도 같이 움직인다. 지도 왼쪽 아래에 염색산단 둘레 작은 그림을 둔다.
- 지도 아래는 두 카드다(2026-12-15 이찬영 요청): 왼쪽 1/3 「바꿔 보기」(배출량 바꾸기, 바람, 재생),
  오른쪽 2/3 「동별 시간별 단계」(동을 골라 시각마다 바꾸기 전·바꾼 뒤 단계를 점으로 본다. 겹치면 겉선을 굵게).
- 바람 「직접 고르기」는 단추 아래 작은 창이다.
- 현황에 적는 숫자(가장 높은 단계, 3단계 이상 동 수, 보여 줄 동 6곳, 그래프 위 요약)를 node 로 돌려 본다.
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
    """화면의 현황 숫자 부분만 꺼내 node 로 돌린다."""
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
    def test_summary_of_one_hour(self):
        """현황: 고른 시각의 가장 높은 단계와 3단계 이상인 동 수. 0단계는 1로 센다."""
        out = numbers(SAMPLE + "console.log(JSON.stringify([sumAt(B, 0), sumAt(A, 0), sumAt(B, 2)]))")
        self.assertEqual(out[0], {"z": [5, 3, 1, 1, 3], "hi": 5, "n3": 3})
        self.assertEqual(out[1], {"z": [3, 3, 1, 1, 3], "hi": 3, "n3": 3})
        self.assertEqual(out[2], {"z": [3, 2, 1, 1, 2], "hi": 3, "n3": 1})

    def test_peak_is_the_highest_level_over_shown_hours(self):
        """동 카드의 '최고': 보는 시각 가운데 가장 높은 단계."""
        out = numbers(SAMPLE + "console.log(JSON.stringify([names.map((_, i) => peakOf(B, i)), names.map((_, i) => peakOf(A, i))]))")
        self.assertEqual(out, [[5, 3, 1, 1, 3], [3, 3, 2, 1, 3]])

    def test_top_zones_same_order_in_both_summaries(self):
        """보여 줄 동: 가장 높은 단계(전·후 가운데 큰 쪽) → 3단계 이상인 시각 수 → 이름 순. 고른 시각과는 상관없어 재생해도 자리가 그대로다."""
        out = numbers(SAMPLE + "console.log(JSON.stringify({ top3: topZones(B, A, names, 3), all: topZones(B, A, names, 9), swap: topZones(A, B, names, 9) }))")
        self.assertEqual(out["top3"], [0, 1, 4])        # 가동(최고 5), 나동·마동(최고 3, 3단계 이상 2개 시각 → 이름 순)
        self.assertEqual(out["all"], [0, 1, 4, 2, 3])   # 다동(바꾼 뒤 2), 라동(1)
        self.assertEqual(out["swap"], out["all"])       # 바꾸기 전·뒤 어느 쪽에서 봐도 같은 순서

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
        """왼쪽 아래 작은 그림(염색산단 둘레): 염색산단 등록 공장 자리를 모두 담는 정사각형이고, 계산 범위 안이다."""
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
    def test_two_maps_each_with_its_summary(self):
        """왼쪽 칸: 바꾸기 전 지도와 현황, 오른쪽 칸: 바꾼 뒤 지도와 현황. 그 아래 두 카드(바꿔 보기 · 동별 시간별 단계)."""
        order = ['id="map_before"', 'id="sumBefore"', 'id="paneEdit"', 'id="paneTbl"', 'id="map_after"', 'id="sumAfter"',
                 'class="card ctl"', 'id="toEdit"', 'id="windMode"', 'id="play"', 'class="card dong"', 'id="dongSel"', 'id="chart"']
        at = [SIM.index(w) for w in order]
        self.assertEqual(at, sorted(at))
        self.assertIn('const MAPS = ["before", "after"].map(mode =>', SIM)
        self.assertIn('title: after ? "바꾼 뒤" : "바꾸기 전",', SIM)  # 지도 왼쪽 위 표
        self.assertIn(".ov3.after .t { background: var(--up); }", SIM)

    def test_left_pane_opens_edit_panel_or_dong_table(self):
        """「배출량 바꾸기 →」·「동별 표로 이동 →」은 왼쪽 칸에 열리고 「닫기」로 바꾸기 전 지도로 돌아온다. 오른쪽 지도는 그대로다."""
        self.assertIn('id="toEdit" aria-controls="paneEdit" aria-expanded="false">배출량 바꾸기 →</button>', SIM)
        # 「배출량 바꾸기 →」는 바꾼 뒤 현황 머리가 아니라 지도 아래 「바꿔 보기」 카드에 있다
        ctl = SIM[SIM.index('<section class="card ctl"'):SIM.index('<section class="card dong"')]
        self.assertIn('id="toEdit"', ctl)
        self.assertIn('<div class="sh"><h2>바꾼 뒤 현황 <small id="chgText"></small></h2></div>', SIM)
        self.assertIn('id="toTbl" aria-controls="paneTbl" aria-expanded="false">동별 표로 이동 →</button>', SIM)
        self.assertIn('$("toEdit").onclick = () => setLeft("edit");', SIM)
        self.assertIn('$("toTbl").onclick = () => setLeft("table");', SIM)
        self.assertIn('$("editClose").onclick = () => { setLeft("map"); $("toEdit").focus(); };', SIM)
        self.assertIn('$("tblClose").onclick = () => { setLeft("map"); $("toTbl").focus(); };', SIM)
        side = SIM[SIM.index('<section class="card side" id="side">'):SIM.index('<section class="card" aria-label="바꾼 뒤">')]
        for w in ('id="paneMap"', 'id="paneEdit"', 'id="paneTbl"', 'id="siteTbl"', 'id="tbl"'):
            self.assertIn(w, side)
        self.assertNotIn('id="map_after"', side)

    def test_hidden_before_map_rests(self):
        """왼쪽 칸에 표를 여는 동안 바꾸기 전 3D 는 쉬고(그리지 않는다), 다시 보일 때 바꾼 뒤 지도와 같은 자리로 맞춘다."""
        self.assertIn('if (m === AFTER_MAP || left === "map") drawView(m, resOf(m), t);', SIM)
        self.assertIn('if (p === "map") { if (AFTER_MAP.v3) b.v3.setView(AFTER_MAP.v3.getView()); b.v3.resume(); } else b.v3.pause();', SIM)

    def test_edit_panel_rows(self):
        """배출량 바꾸기: 한 줄에 배출원 · 조업 시간 · 조업 중 배출량 · 옮기기(넓은 구역은 옮기지 않는다). 바꾼 줄과 바꾼 수를 알려 준다."""
        self.assertIn("<span>배출원 ${SITES.length}곳</span><span>조업 시간</span><span>조업 중 배출량</span>", SIM)
        self.assertIn('<span class="dash">넓은 구역</span>', SIM)
        self.assertIn(".erow.changed { background: var(--up-soft); }", SIM)
        self.assertIn('$("editCnt").textContent = n ? `${n}곳 바꿈` : "아직 바꾼 곳 없음";', SIM)
        self.assertIn('id="resetBtn">처음 값으로</button>', SIM)
        self.assertIn("+ 지도에서 새 배출원 놓기", SIM)
        self.assertIn("조업 시간을 줄이면 '조업 밖' 배출량 칸이 나와요.", SIM)
        self.assertIn('<div class="c-off"${always(o) ? " hidden" : ""}>', SIM)  # 하루 내내 조업이면 조업 밖 칸을 숨긴다

    def test_summary_shows_counts_and_six_zones(self):
        """현황: 가장 높은 단계(5단계 가운데)와 3단계 이상 동 수(동 수 가운데), 동 6곳. 단계 색은 levels.css 에서 읽는다."""
        self.assertIn("const TOPN = 6", SIM)
        self.assertIn('gauge(s.hi, 5, "단계", "가장 높은 단계", `var(--l${s.hi})`', SIM)
        self.assertIn('gauge(s.n3, ZONES.length, "곳", "3단계 이상 동"', SIM)
        self.assertIn("/ 최고 ${pk}", SIM)
        self.assertIn("topZones(BEFORE, AFTER, ZONES.map(z => z.name), TOPN)", SIM)  # 동 이름만 쓴다(사업장 이름 없음)

    def test_two_cards_split_one_third_two_thirds(self):
        """지도 아래 두 카드: 왼쪽 「바꿔 보기」 1/3, 오른쪽 「동별 시간별 단계」 2/3. 좁은 화면은 한 줄로 쌓는다."""
        self.assertIn(".ctlrow { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 2fr);", SIM)
        self.assertIn("@media (max-width: 1100px) { .cmp, .ctlrow { grid-template-columns: 1fr; } }", SIM)
        self.assertNotIn('id="strip"', SIM)  # 예전 시간 띠는 그래프로 바꿨다

    def test_dong_chart_shows_before_and_after_per_hour(self):
        """동별 시간별 단계 그래프: 단계마다 가로줄, 시각마다 바꾸기 전(빈 동그라미)·바꾼 뒤(찬 동그라미).
        두 단계가 같으면 점이 겹치므로 한 점에 겉선을 굵게 긋는다. 동을 고르지 않으면 동마다 가장 높은 단계를 쓴다."""
        self.assertIn("const seriesOf = (R, z) => R.map(r => (z == null ? Math.max(...r.zl.map(disp)) : disp(r.zl[z])));", SIM)
        self.assertIn('if (a[i] === b[i]) s += `<circle cx="${x}" cy="${Y(a[i])}" r="${f1(r + 0.5)}" style="fill:${lc(a[i])};stroke:var(--ink);stroke-width:2.8"></circle>`;', SIM)
        self.assertIn("style=\"fill:#fff;stroke:${lc(b[i])};stroke-width:2.6\"", SIM)  # 바꾸기 전: 속이 빈 점
        self.assertIn('<option value="">전체 (동마다 가장 높은 단계)</option>', SIM)
        for w in ("3단계 이상 동·시간", "낮아지는 동", "높아지는 동", "3단계 이상 시각"):
            self.assertIn(w, SIM)
        self.assertIn("const s = stripSum(BEFORE, AFTER)", SIM)
        self.assertIn('<span><i class="s"></i>같은 단계(겹친 점)</span>', SIM)

    def test_chart_picks_the_hour(self):
        """그래프의 시각 칸을 누르거나 좌우 화살표 글쇠로 두 지도가 볼 시각을 고른다. 재생을 멈춘다."""
        self.assertIn('$("chart").addEventListener("click", e => { const c = e.target.closest("[data-h]"); if (c) { stopPlay(); sel = +c.dataset.h; drawAll(); } });', SIM)
        self.assertIn('id="chart" tabindex="0" role="slider" aria-label="시각 고르기(그래프)"', SIM)
        self.assertIn('box.setAttribute("aria-valuenow", sel);', SIM)

    def test_dong_select_syncs_with_maps_and_table(self):
        """그래프의 「동 고르기」는 지도·동별 표와 같은 동을 고른다. 그래프에서 고를 때는 다가가지 않고 테두리만 긋는다."""
        self.assertIn('$("dongSel").value = selZ == null ? "" : String(selZ);', SIM)
        self.assertIn("setSel(v == null ? selZ : v, true, false)", SIM)
        self.assertIn("MAPS.forEach(m => { if (m.v3) m.v3.selectZone(selZ, fly && m === AFTER_MAP); });", SIM)

    def test_assumption_note_under_the_cards(self):
        self.assertIn('<p class="footnote" role="note">가정 화면이에요. 실제 예보가 아니며, 결과는 저장하지 않고 리포트에도 넣지 않아요.</p>', SIM)
        self.assertLess(SIM.index('id="chart"'), SIM.index('class="footnote"'))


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
        보여 주기만 하고 계산에는 쓰지 않는다. 그림을 받지 못하면 둘레 없이 그린다. 출처를 설명에 적는다."""
        self.assertIn('im.src = "/data/context.webp";', JS3D)
        self.assertIn("const CONTEXT_L = 28000", JS3D)
        self.assertIn("fShape.holes.push(", JS3D)  # 계산 범위(칸) 자리는 비우고 그 둘레만
        self.assertIn("if (!im) return;", JS3D)
        self.assertIn("공개 데이터: 브이월드 도로·하천·용도지역, Copernicus DEM GLO-30", SIM)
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
        labels = ["하수 처리 시설 1 · 비산7동", "음식물 처리 시설 · 상중이동", "염색산단 등록 공장 155곳", "제3산단(산단 안에 고르게 둔 가정)"]
        body = part + "\nconsole.log(JSON.stringify(" + json.dumps(labels, ensure_ascii=False) + ".map(label => tagName({ label }))));"
        r = subprocess.run([NODE, "-e", body], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertEqual(json.loads(r.stdout), ["하수 처리 시설 1 ·", "음식물 처리 시설", "염색산단", "제3산단"])
        self.assertIn("const name = tagName(s);", SIM)  # 바꾼 뒤 현황 글
        self.assertIn("txt: `${tagName(s)} ${Math.round(f[j] * 100)}%`", SIM)  # 지도 위 주황 글자


class WindPopupTest(unittest.TestCase):
    def test_pick_wind_in_small_popup(self):
        """바람: 「예보 바람 | 직접 고르기」. 직접 고르기는 단추 아래 작은 창에서 풍향·풍속을 고른다. 닫기·Esc·창 바깥으로 닫는다."""
        self.assertIn('[["fcst", "예보 바람"], ["fixed", "직접 고르기"]]', SIM)
        pop = SIM[SIM.index('<div class="pop" id="windPop" role="dialog" aria-label="바람 직접 고르기" hidden>'):SIM.index('id="play"')]
        for w in ('id="dir"', 'id="speed"', 'id="windClose"'):
            self.assertIn(w, pop)
        self.assertIn('if (!$("windPop").hidden) closePop(true);', SIM)
        self.assertIn("if (!e.composedPath().includes(WSEL)) closePop(false);", SIM)
        self.assertNotIn('id="fixedBox"', SIM)  # 예전처럼 화면에 늘 펼쳐 두지 않는다

    def test_forecast_wind_keeps_source(self):
        self.assertIn("출처: 기상청", SIM)


if __name__ == "__main__":
    unittest.main()

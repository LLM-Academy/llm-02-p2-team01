"""구청 화면 의심 구역 탭: 역추적 지도 2D ↔ 3D 토글과 카드 이름(2026-12-15 이찬영 요청).

- 역추적 지도 위 띠의 「2D | 3D」 단추로 평면 역추적 지도와 3D 냄새 예측 지도를 오간다. 처음은 2D 다.
- 3D 는 다른 탭과 같은 3D 지도 칸(#mapCard, iframe 하나)을 역추적 지도 자리에 겹쳐 보인다(CSS body.s3d).
  iframe 을 다른 곳으로 옮기면 지도를 처음부터 다시 불러오므로 옮기지 않는다.
  그래서 3D 지도 칸의 자리·높이 값은 역추적 지도 칸(.susgrid, .smapbox)과 같아야 한다.
- 2D 와 3D 는 같은 자리를 본다(2026-12-15 이찬영 요청). 2D 지도는 끌어서 옮기고 휠·단추로 확대한다(SV).
  3D 로 가면 2D 가 보던 가운데·배율을 3D 지도에 보내고(sumgil-suspect 의 cam), 2D 로 돌아올 때는 3D 지도가 보던 자리를 물어(get) 그 자리로 그린다.
- 3D 지도에도 의심 후보 번호를 찍는다(sumgil-suspect 의 cands). 번호·자리·몫만 보내고 사업장 이름은 보내지 않는다.
  3D 지도(prototype/index.html)는 주민 화면과 같이 쓰는 파일이라, 끼워 넣은 지도(EMBED)에서 바깥 화면이 보낼 때만 그린다.
- 3D 지도는 값을 새로 만들지 않는다. 동을 고르면 그 동을 예측 단계 색으로 칠한다(sumgil-zones, 동 id 와 단계만).
  의심 구역 3D 를 본 뒤 다른 탭으로 가면 그 탭들이 쓰는 처음 화면으로 돌려놓고 후보 번호를 걷는다(home: true).
  의심 구역 3D 를 보는 동안에는 배출원 쪽이 어두워지지 않게 '고른 동만 밝게'를 걷는다(undim).
- 카드 이름: 「의심되는 산업단지」(예전 「냄새가 온 산업단지」). 「의심되는 사업장」(예전 「냄새 몫 TOP 5」)은 2026-12-16 「의심 후보 목록」에 합쳤다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")
MAP = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")
NODE = shutil.which("node") or next((p for p in [os.path.expanduser("~/.local/node/bin/node")] if os.path.exists(p)), None)
CSS = re.sub(r"/\*.*?\*/", "", PAGE[PAGE.index("<style>"):PAGE.index("</style>")], flags=re.S)


def body(name: str) -> str:
    i = PAGE.index(f"function {name}(")
    return PAGE[i:PAGE.index("\nfunction ", i + 1)]


def rules(selector: str) -> list[dict]:
    """화면 CSS 에서 선택자가 꼭 selector 인 규칙들의 선언을 적힌 순서대로({속성: 값})."""
    out = []
    for sel, decl in re.findall(r"([^{}]+)\{([^{}]*)\}", CSS):
        if sel.strip() == selector:
            out.append({k.strip(): v.strip() for k, v in (d.split(":", 1) for d in decl.split(";") if ":" in d)})
    return out


def pick(d: dict, keys: list[str]) -> dict:
    return {k: d.get(k) for k in keys}


class ToggleTest(unittest.TestCase):
    def test_starts_in_2d(self):
        self.assertIn("\nS.s3d = false;  // 의심 구역 역추적 지도 보기: 2D(처음) ↔ 3D\n", PAGE)

    def test_toggle_is_a_pressed_button_pair_in_the_map_bar(self):
        seg = PAGE[PAGE.index("const mapSeg = () =>"):PAGE.index("function renderSuspect(")]
        self.assertIn('role="group" aria-label="지도 보기 방식"', seg)
        self.assertIn('[["2d", "2D"], ["3d", "3D"]]', seg)
        self.assertIn('data-smap="${k}" aria-pressed="${(k === "3d") === S.s3d}"', seg)
        self.assertIn("${mapSeg()}", body("renderSuspect"))  # 역추적 지도 위 띠 안

    def test_click_switches_and_keeps_keyboard_focus(self):
        i = PAGE.index('e.target.closest("[data-smap]")')
        h = PAGE[i:PAGE.index("});", i)]
        self.assertIn('const to3 = el.dataset.smap === "3d"; if (to3 === S.s3d) return;', h)
        self.assertIn('S.s3d = to3; render(); refocus(`[data-smap="${el.dataset.smap}"]`);', PAGE)

    def test_3d_only_in_suspect_tab(self):
        self.assertIn('document.body.classList.toggle("s3d", S.view === "suspect" && S.s3d);', body("render"))

    def test_note_says_what_3d_shows(self):
        # 3D 안내 글은 「자세히」로 내렸다가 「자세히」째 뺐다(2026-12-16 이찬영 요청: 탭 맨 아래 「자세히」(설명글·출처), 의심 후보 목록의 경고, 「예측」 칩을 뺐다)
        self.assertNotIn("3D 지도는 예측 냄새 흐름", PAGE)

    def test_chosen_dong_gets_a_dark_thick_edge_in_3d(self):
        # 2D 역추적 지도처럼 고른 동은 진한 선(#1b2430)으로 두른다. 요약 칸에서 칠하는 동은 단계 색 선 그대로다
        i = MAP.index('e.data.type !== "sumgil-zones"')
        blk = MAP[i:MAP.index("\n  });", i)]
        self.assertIn("const tok = ++zoneTok, edge = !!e.data.edge;", blk)
        self.assertIn('new LineMaterial({ color: 0x1b2430, linewidth: 2.5, transparent: true, depthTest: false })', blk)
        self.assertIn("if (tok !== zoneTok) return;", blk)  # 그 사이에 다른 동을 고르면 늦게 온 선을 그리지 않는다
        self.assertIn('import(`three/addons/lines/${n}.js`)', MAP)  # 굵은 선은 이때만 불러온다


class OverlapTest(unittest.TestCase):
    """3D 지도 칸(#mapCard)이 역추적 지도 칸(.smapbox) 자리에 꼭 겹친다."""

    BOX = ["position", "top", "height", "min-height"]

    def test_one_map_iframe_stays_in_its_card(self):
        self.assertEqual(PAGE.count("<iframe"), 1)
        self.assertRegex(PAGE, r'<section class="card mapcard" id="mapCard">\s*<div class="cardhead">.*?</div>\s*<iframe id="map" ')
        self.assertNotRegex(PAGE, r'(appendChild|append|prepend|insertBefore|before|after)\(\$\("(map|mapCard)"\)')  # 옮기면 지도를 다시 불러온다

    def test_same_columns_and_gap(self):
        sus, grid, s3d = rules(".susgrid"), rules(".grid"), rules("body.s3d .grid.full")
        self.assertEqual(len(sus), 2); self.assertEqual(len(s3d), 2)  # 넓은 화면, 좁은 화면
        self.assertEqual(s3d[0]["grid-template-columns"], sus[0]["grid-template-columns"])
        self.assertEqual(s3d[1]["grid-template-columns"], sus[1]["grid-template-columns"])
        self.assertEqual(grid[0]["gap"], sus[0]["gap"])
        self.assertEqual(rules("body.s3d .grid.full > #mainCard")[0]["grid-area"], "1 / 1 / 2 / -1")  # 왼쪽 카드와 띠는 두 칸을 다 쓴다

    def test_same_box_wide_and_narrow(self):
        box, card, narrow = rules(".smapbox"), rules("body.s3d .grid.full > .mapcard"), rules(".susgrid > .smapbox")
        self.assertEqual(len(box), 2); self.assertEqual(len(card), 3); self.assertEqual(len(narrow), 1)
        self.assertEqual(pick(card[0], self.BOX), pick(box[0], self.BOX))
        self.assertEqual(card[0]["grid-area"], "1 / 2 / 2 / 3"); self.assertEqual(card[0]["display"], "block")
        self.assertEqual(card[1], box[1])  # 메뉴가 왼쪽에 있는 넓은 화면
        self.assertIn("@media (min-width: 1025px) { .smapbox {", PAGE)
        self.assertIn("@media (min-width: 1025px) { body.s3d .grid.full > .mapcard {", PAGE)
        self.assertEqual(pick(card[2], self.BOX), pick(narrow[0], self.BOX))  # 좁은 화면은 지도가 맨 위
        self.assertEqual(card[2]["grid-area"], "1 / 1 / 2 / 2")

    def test_bar_stays_on_top_and_map_takes_the_mouse(self):
        self.assertEqual(rules("body.s3d .smapbox")[0]["pointer-events"], "none")
        self.assertEqual(rules("body.s3d .smapbox .smbar")[0]["pointer-events"], "auto")
        self.assertEqual(rules("body.s3d .smapbox .smsvg, body.s3d .smapbox .smcard")[0], {"visibility": "hidden"})  # 자리는 남긴다(2D 지도 여백 계산)
        self.assertEqual(rules("body.s3d .mapcard > .cardhead")[0], {"display": "none"})
        self.assertLess(PAGE.index('id="mapCard"'), PAGE.index('id="mainCard"'))  # 뒤에 오는 띠가 3D 지도 위에 그려진다


HARNESS = """
const sent = []; let rafQ = [];
const requestAnimationFrame = f => (rafQ.push(f), rafQ.length);
const flush = () => { let n = 0; while (rafQ.length && n++ < 10) { const q = rafQ; rafQ = []; q.forEach(f => f()); } };
const location = { origin: "o" };
const els = { map: { contentWindow: { postMessage: m => sent.push(JSON.parse(JSON.stringify(m))) } }, mapWhen: {} };
const $ = id => els[id];
const bare = s => s;
const S = { view: "suspect", s3d: false, sAll: true, zone: "A", kpi: null, cand: 0 };
let M = { cols: [{ now: true, t: { label: "t" }, full: "" }], idx: 0, live: true };
let SM = { t: {}, cands: [{ x: 1, y: 2, share: .5, n: "이름은 보내지 않는다" }, { x: 3, y: 4, share: .25 }] };
const lvOf = (t, z) => ({ A: 2, B: 3 })[z];
const RANKC = ["#d6423f", "#ee7b30", "#e0a21a"], LETTER = "ABC", pctText = v => Math.round(v * 100) + "%%";
const curV = () => ({ cx: 10, cy: 20, u: 3 });
%s
// 한 번 다시 그리기(render 의 끝: syncMap → sendZones). now: 바로 보낸 것, later: 두 프레임 뒤에 보낸 것
const step = f => { sent.length = 0; f(); syncMap(); sendZones(false); const now = sent.splice(0); flush(); return { now, later: sent.splice(0) }; };
const out = {};
out.flat = step(() => {});
out.all3d = step(() => { S.s3d = true; });
out.dong = step(() => { S.sAll = false; S.zone = "B"; });
out.again = step(() => {});
out.backAll = step(() => { S.sAll = true; });
out.to2d = step(() => { S.s3d = false; });
out.dong2 = step(() => { S.s3d = true; S.sAll = false; });
out.toLive = step(() => { S.view = "live"; });
KZ = [[["A", 2]]]; S.kpi = 0; sent.length = 0; sendZones(true);
out.kpi = { sent: sent.splice(0), kz: KZ[0].length };
console.log(JSON.stringify(out));
"""
VIEW = {"type": "sumgil-view", "view": "now", "idx": 0, "compact": True, "wx": True}


def view(zone, **more):
    return {**VIEW, "zone": zone, **more}


def zones(zs, blink, edge=False):
    m = {"type": "sumgil-zones", "zones": [{"id": i, "lv": lv} for i, lv in zs], "blink": blink}
    if edge:
        m["edge"] = True  # 의심 구역에서 고른 동은 2D 지도처럼 진한 선으로 두른다
    return m


def sus(cam=False):
    m = {"type": "sumgil-suspect", "cands": [
        {"x": 1, "y": 2, "n": 1, "bg": "#d6423f", "fg": "#fff", "text": "후보 A 50%", "on": True},
        {"x": 3, "y": 4, "n": 2, "bg": "#ee7b30", "fg": "#1f2328", "text": "후보 B 25%", "on": False}]}
    if cam:
        m["cam"] = {"x": 10, "y": 20, "u": 3}
    return m


@unittest.skipUnless(NODE, "node 가 없어 화면 코드를 돌릴 수 없어요")
class MessageTest(unittest.TestCase):
    """바깥 화면이 3D 지도에 보내는 신호를 화면 코드 그대로 돌려 본다(syncMap · moveMap3 · sendZones)."""

    @classmethod
    def setUpClass(cls):
        code = PAGE[PAGE.index("let S3 = null, S3_HOME = false, S3_WAIT = 0, S3_DIRTY = false, CAM = null;"):PAGE.index('$("kpis").addEventListener("click"')]
        cls.out = json.loads(subprocess.run([NODE, "-e", HARNESS % code], capture_output=True, text=True, check=True).stdout)

    def test_2d_sends_nothing_new(self):
        self.assertEqual(self.out["flat"], {"now": [view("A")], "later": []})

    def test_3d_all_shows_candidates_then_moves_to_the_2d_view(self):
        o = self.out["all3d"]
        self.assertEqual(o["now"], [view("A", undim=True), sus()])  # 칸 크기가 바뀌는 중이라 카메라는 아직 옮기지 않는다
        self.assertEqual(o["later"], [sus(cam=True)])  # 2D 지도가 보던 가운데·배율로. 동을 칠하지 않는다

    def test_3d_zone_is_painted_in_level_colour_and_moved_once(self):
        o = self.out["dong"]
        self.assertEqual(o["now"], [view("B", undim=True), sus(), zones([("B", 3)], False, edge=True)])
        self.assertEqual(o["later"], [sus(cam=True), zones([("B", 3)], False, edge=True)])  # 새로 골랐을 때만 카메라를 옮긴다
        self.assertEqual(self.out["again"], {"now": [view("B", undim=True), sus(), zones([("B", 3)], False, edge=True)], "later": []})  # 다시 그릴 때는 사람이 옮겨 둔 자리 그대로

    def test_back_to_all_clears_paint_and_moves(self):
        o = self.out["backAll"]
        self.assertEqual(o["now"], [view("B", undim=True), sus(), zones([], False)])
        self.assertEqual(o["later"], [sus(cam=True)])

    def test_to_2d_leaves_the_hidden_map_alone(self):
        self.assertEqual(self.out["to2d"], {"now": [view("B")], "later": []})
        self.assertEqual(self.out["dong2"]["later"], [sus(cam=True), zones([("B", 3)], False, edge=True)])

    def test_leaving_the_tab_restores_the_shared_map(self):
        o = self.out["toLive"]  # 3D 를 보다가 다른 탭으로: 처음 화면으로 돌리고 후보 번호를 걷는다
        self.assertEqual(o["now"], [view("B"), zones([], False)])
        self.assertEqual(o["later"], [view("B", undim=True, home=True), {"type": "sumgil-suspect", "cands": []}])

    def test_candidates_carry_no_names(self):
        for m in self.out["all3d"]["now"] + self.out["all3d"]["later"]:
            for c in m.get("cands", []):
                self.assertEqual(set(c), {"x", "y", "n", "bg", "fg", "text", "on"})
                self.assertRegex(c["text"], r"^후보 [ABC] \d+%$")

    def test_live_summary_paint_is_untouched(self):
        self.assertEqual(self.out["kpi"], {"sent": [zones([("A", 2)], True)], "kz": 1})  # 요약 칸 목록(KZ)에 동을 끼워 넣지 않는다


class MapSideTest(unittest.TestCase):
    def test_view_message_fields(self):
        b = body("syncMap")
        self.assertIn('const msg = { type: "sumgil-view", view, idx, zone: S.zone, compact: true, wx: true };', b)
        self.assertEqual(re.findall(r"msg\.(\w+) =", b), ["undim", "home"])
        self.assertIn('if (S.view === "suspect" && S3 && S3 !== "all" && SM) { zs.push([S3, lvOf(SM.t, S3)]); blink = false; edge = true; }', PAGE)

    def test_map_handles_undim_and_home(self):
        i = MAP.index('e.data.type !== "sumgil-view"')
        h = MAP[i:MAP.index("if (TL[v] && TL[v]().length)", i)]
        line = 'if (e.data.undim) { state.focus = false; if (e.data.home) document.getElementById("homeView").click(); }'
        self.assertIn(line, h)
        self.assertLess(h.index("if (zone !== state.zone) state.focus = true;"), h.index(line))  # 동이 바뀌어 어두워진 것을 그 뒤에 걷는다

    def test_map_draws_candidates_only_when_embedded_and_told(self):
        i = MAP.index('e.data.type !== "sumgil-suspect"')
        self.assertEqual(MAP.count('"sumgil-suspect"'), 2)  # 설명 한 번, 듣는 곳 한 번
        self.assertLess(MAP.rindex("\nif (EMBED) {", 0, i), i)
        self.assertGreater(MAP.index("\nconst PICK = EMBED", i), i)  # 끼워 넣은 지도 안에서만 듣는다
        h = MAP[MAP.rindex("addEventListener", 0, i):MAP.index("\n  });", i)]
        self.assertIn("if (e.origin !== location.origin", h)
        self.assertIn('el.textContent = c.n; b.textContent = c.text;', h)  # 받은 글을 HTML 로 넣지 않는다
        self.assertNotIn("innerHTML", h)
        self.assertIn('addLabel("", c.x, c.y, 60, "pin" + (c.on ? " open" : ""))', h)  # pin: 겹쳐도 숨기지 않는 기호
        self.assertIn("susLb.forEach(lb => { lb.el.remove(); labels.splice(labels.indexOf(lb), 1); });", h)  # 다시 받으면 앞의 것을 걷는다

    def test_map_looks_at_the_2d_view_north_up(self):
        i = MAP.index('e.data.type !== "sumgil-suspect"')
        h = MAP[i:MAP.index("\n  });", i)]
        self.assertIn("const r = Math.max(controls.minDistance, d.cam.u * h / (2 * tan));", h)  # 화면 1px = u m 가 되는 거리
        self.assertIn("flyTo({ r, phi: 0.001, theta: 0, target: new THREE.Vector3(d.cam.x, groundY(d.cam.x, d.cam.y) || 0, -d.cam.y) }, FLY_MS);", h)  # 북쪽이 위, 바로 위에서(기울이지 않는다)
        self.assertIn('e.source.postMessage({ type: "sumgil-cam", x: c.target.x, y: -c.target.z, u: 2 * c.r * tan / h }, location.origin)', h)  # 보던 자리를 같은 단위로 돌려준다

    def test_refit_after_resize_and_late_map(self):
        self.assertIn("function refit3() { if (S3) moveMap3(); }", PAGE)
        self.assertIn("drawSusMap(); clearTimeout(s3Tm); s3Tm = setTimeout(refit3, 200);", PAGE)  # 크기를 바꾸는 동안에는 기다린다
        self.assertIn('e.data.type === "sumgil-ready") { S3 = null; syncMap(); zSent = false; sendZones(false); }', PAGE)


PAN = """
const H = {}; const on = (t, f) => { (H[t] = H[t] || []).push(f); };
const document = { addEventListener: on, querySelector: () => null }, addEventListener = on;
let rafQ = []; const requestAnimationFrame = f => (rafQ.push(f), 1);
const S = { s3d: false }; let SM_VB = [-1000, -2000, 4000, 8000], drawn = 0;
const box = { clientWidth: 400 }, $ = () => box, drawSusMap = () => { drawn++; };
%s
const svg = { closest: s => s === ".smsvg" ? { getBoundingClientRect: () => ({ left: 0, top: 0, width: 400, height: 800 }) } : null };
const out = { fit: curV() };
H.wheel.forEach(f => f({ target: svg, clientX: 300, clientY: 600, deltaY: -50, preventDefault() {} }));
out.wheel = SV; out.draws = (rafQ.splice(0).forEach(f => f()), drawn);
H.pointerdown.forEach(f => f({ target: svg, button: 0, clientX: 100, clientY: 100 }));
H.pointermove.forEach(f => f({ clientX: 102, clientY: 101 })); out.wobble = svMoved;
H.pointermove.forEach(f => f({ clientX: 150, clientY: 80 })); out.drag = SV; H.pointerup.forEach(f => f({}));
SV = null; for (let i = 0; i < 40; i++) H.wheel.forEach(f => f({ target: svg, clientX: 200, clientY: 400, deltaY: -60, preventDefault() {} })); out.min = SV.u;
for (let i = 0; i < 80; i++) H.wheel.forEach(f => f({ target: svg, clientX: 200, clientY: 400, deltaY: 60, preventDefault() {} })); out.max = SV.u;
S.s3d = true; SV = null; H.wheel.forEach(f => f({ target: svg, clientX: 200, clientY: 400, deltaY: -60, preventDefault() {} })); out.in3d = SV;
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "node 가 없어 화면 코드를 돌릴 수 없어요")
class PanZoomTest(unittest.TestCase):
    """2D 역추적 지도 옮기기·확대를 화면 코드 그대로 돌려 본다."""

    @classmethod
    def setUpClass(cls):
        code = PAGE[PAGE.index("let SV = null, svRaf = 0, svDrag = null, svMoved = false;"):PAGE.index("// 보던 범위(a)에서 새 범위(b)로")]
        cls.out = json.loads(subprocess.run([NODE, "-e", PAN % code], capture_output=True, text=True, check=True).stdout)

    def test_fitted_view_is_read_from_the_drawn_range(self):
        self.assertEqual(self.out["fit"], {"cx": 1000, "cy": -2000, "u": 10})

    def test_wheel_keeps_the_pointed_spot(self):
        v, f = self.out["wheel"], self.out["fit"]
        self.assertLess(v["u"], f["u"])  # 위로 굴리면 확대
        self.assertAlmostEqual(v["cx"] + 100 * v["u"], f["cx"] + 100 * f["u"])  # 마우스가 가리킨 자리(가운데에서 오른쪽 100px)
        self.assertAlmostEqual(v["cy"] - 200 * v["u"], f["cy"] - 200 * f["u"])
        self.assertEqual(self.out["draws"], 1)

    def test_drag_moves_the_map_with_the_pointer(self):
        v, w = self.out["drag"], self.out["wheel"]
        self.assertFalse(self.out["wobble"])  # 5px 안쪽은 누르기
        self.assertAlmostEqual(v["cx"], w["cx"] - 50 * w["u"]); self.assertAlmostEqual(v["cy"], w["cy"] - 20 * w["u"]); self.assertEqual(v["u"], w["u"])

    def test_zoom_limits_and_2d_only(self):
        self.assertEqual([self.out["min"], self.out["max"]], [0.6, 60])
        self.assertIsNone(self.out["in3d"])  # 3D 지도는 스스로 끌고 확대한다

    def test_choosing_a_zone_or_all_fits_again(self):
        self.assertIn("else if (d.sall != null) { S.sAll = true; S.cand = 0; S.syncPark = true; SV = null; }", PAGE)
        self.assertIn("else if (d.z) { S.zone = d.z; S.cand = 0; S.syncPark = true; S.sAll = false; SV = null; }", PAGE)
        self.assertIn("if (SM_VB && SM_KEY !== key && !SV && !matchMedia", PAGE)

    def test_3d_to_2d_takes_the_3d_view_only_if_moved(self):
        self.assertIn("const c = await askCam();", PAGE)
        self.assertIn("if (c && CAM && c.u > 0 && (Math.abs(c.x - CAM.x) > c.u || Math.abs(c.y - CAM.y) > c.u || Math.abs(c.u / CAM.u - 1) > .005)) SV = { cx: c.x, cy: c.y, u: clampU(c.u) };", PAGE)

    def test_zoom_buttons(self):
        b = body("renderSuspect")
        self.assertIn('<div class="smzoom" role="group" aria-label="지도 확대·축소"><button type="button" data-szoom="in" aria-label="확대" title="확대">+</button>', b)
        self.assertIn('<button type="button" data-sfit title="고른 동·전체에 다시 맞춰요"${S.s3d || SV ? "" : " hidden"}>맞춤</button>', b)


class NameTest(unittest.TestCase):
    def test_card_names(self):
        self.assertIn('aria-label="의심되는 산업단지">${shd("의심되는 산업단지", `<span class="note">공개 자료</span>`)}', PAGE)  # 산단이 없을 때
        # 머리의 산단 단추는 파이로 옮기고, 그 자리에 「공개 자료 전체 보기 →」를 두었다(2026-12-16 이찬영 요청)
        self.assertIn('aria-label="의심되는 산업단지">${shd("의심되는 산업단지", info ? `<button type="button" class="go" data-pkall>공개 자료 전체 보기 →</button>` : "")}', body("parkCard"))
        self.assertEqual(PAGE.count("data-pkall>공개 자료 전체 보기 →</button>"), 1)
        self.assertIn('`<div class="pkprod"><div class="slabel">등록 공장 생산품</div>`', body("parkCard"))
        self.assertNotIn("글에 많이 나온 말과 공장 수", PAGE)
        self.assertIn('aria-label="후보 역추적">${shd("후보 역추적"', body("histCard"))  # 예전 「후보 ○가 의심되던 시간」(2026-12-16 이찬영 요청)
        self.assertIn('aria-label="의심 후보 목록">${shd("의심 후보 목록")}', body("candTable"))  # 「예측」 칩·경고 없이(2026-12-16 이찬영 요청: 탭 맨 아래 「자세히」(설명글·출처), 의심 후보 목록의 경고, 「예측」 칩을 뺐다)
        self.assertNotIn('aria-label="의심되는 사업장"', PAGE)  # 2026-12-16 의심 후보 목록에 합쳤다
        self.assertIn("「의심되는 산업단지」 칸에서 공개 자료로 볼 수 있어요.", body("candTable"))
        self.assertNotIn("냄새가 온 산업단지", PAGE)
        self.assertNotIn('"냄새 몫 TOP 5"', PAGE)

    def test_rows_below_third_are_still_not_candidates(self):
        b = body("candTable")
        self.assertIn('<tr class="dim"><td><i class="rank" style="background:#d5dbe1" aria-hidden="true"></i>${cands.length + j + 1}위</td>', b)  # 누를 수 없는 회색 줄


if __name__ == "__main__":
    unittest.main()

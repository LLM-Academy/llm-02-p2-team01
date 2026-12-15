"""구청 "배출 변경 시뮬레이션" 화면의 3D 지도(prototype/sim3d.js, screens/public-sim.html)의 약속을 본다.

- 3D 는 평면 지도와 같은 칸 단계를 칠하기만 한다(확산을 새로 계산하지 않는다). 격자도 시뮬레이션 계산 격자와 같다.
- 화면을 열 때 불러오고(평면 지도는 3D 를 못 열 때만), 첫 화면 3D 지도(index.html)와 같은 Three.js 판을 쓴다.
- 바꾸기 전·바꾼 뒤 지도를 하나씩 만든다(2026-12-15). 나란히 둔 배치와 같이 움직이기는 test_officer_sim_compare.py 가 본다.
- 저장·전송 없음, "가정" 표시, 배출원 자리 고르기는 3D 지도를 눌러서, 재생 단추.
- 보이는 색을 만드는 도우미(칠하기·섞기·건물 물들이기·바람 화살표·동 이름표 글자)를 node 로 돌려 본다.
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
SIM = (ROOT / "prototype" / "screens" / "public-sim.html").read_text(encoding="utf-8")
JS3D = (ROOT / "prototype" / "sim3d.js").read_text(encoding="utf-8")
INDEX = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")
LEVELS = (ROOT / "prototype" / "levels.css").read_text(encoding="utf-8")
NODE = shutil.which("node") or next((p for p in [os.path.expanduser("~/.local/node/bin/node")] if os.path.exists(p)), None)
# 단계 색(levels.css --l1~--l5) → [r, g, b]. 0단계는 칠하지 않는다
COLS = [[0, 0, 0]] + [[int(h[i:i + 2], 16) for i in (0, 2, 4)]
                      for _, h in sorted(re.findall(r"--l([1-5]):\s*#([0-9a-fA-F]{6})", LEVELS))]


def load(path: Path) -> dict:
    t = path.read_text(encoding="utf-8")
    return json.loads(t[t.index("{"):t.rindex("}") + 1])


def helpers(body: str):
    """sim3d.js 의 도우미 부분만 꺼내(Three.js 없이) node 로 돌린다."""
    part = JS3D[JS3D.index("// ---- 3D 도우미 ("):JS3D.index("// ---- 3D 도우미 끝 ----")]
    r = subprocess.run([NODE, "-e", part + body], capture_output=True, text=True)
    if r.returncode:
        raise AssertionError(r.stderr[-2000:])
    return json.loads(r.stdout)


@unittest.skipUnless(NODE, "node 가 없어 3D 도우미 확인을 건너뛴다")
class HelperTest(unittest.TestCase):
    def test_paint_keeps_level_colors(self):
        """칸 하나를 칠하면 그 칸과 둘레는 그 단계 색 그대로다(흐림은 투명도만 퍼뜨린다). 0단계만 있으면 아무것도 칠하지 않는다."""
        self.assertEqual(len(COLS), 6)
        out = helpers(f"""
const cols = {json.dumps(COLS)}, nx = 9, ny = 7, lv = new Uint8Array(nx * ny), at = (r, c) => (r * nx + c) * 4;
const empty = paintPM(lv, nx, ny, cols);
lv[3 * nx + 4] = 5;
const b = mixTo(new Uint8Array(nx * ny * 4), paintPM(lv, nx, ny, cols), paintPM(lv, nx, ny, cols), 1);
console.log(JSON.stringify({{ emptyMax: Math.max(...empty), centre: Array.from(b.slice(at(3, 4), at(3, 4) + 4)),
  side: Array.from(b.slice(at(3, 5), at(3, 5) + 4)), far: b[at(0, 0) + 3], beyond: b[at(3, 7) + 3] }}));""")
        self.assertEqual(out["emptyMax"], 0)
        self.assertEqual(out["centre"][:3], COLS[5])
        self.assertEqual(out["side"][:3], COLS[5])
        self.assertLess(out["side"][3], out["centre"][3])
        self.assertEqual(out["far"], 0)
        self.assertEqual(out["beyond"], 0)  # 흐림은 둘레 2칸(80m)까지만

    def test_level_one_is_clear_and_higher_levels_stronger(self):
        """같은 넓이를 칠하면 단계가 높을수록 진하다. 1단계(1 OU 미만, 못 느끼는 농도)는 칠하지 않는다. 첫 화면 3D 지도와 같은 투명도다."""
        out = helpers(f"""
const cols = {json.dumps(COLS)}, nx = 15, ny = 15;
const alphaOf = l => {{ const lv = new Uint8Array(nx * ny).fill(l); return paintPM(lv, nx, ny, cols)[(7 * nx + 7) * 4 + 3]; }};
console.log(JSON.stringify([1, 2, 3, 4, 5].map(alphaOf)));""")
        self.assertEqual([round(a) for a in out], [0, 95, 130, 160, 185])
        self.assertIn("const ALPHA = [0, 0, 95, 130, 160, 185];", INDEX)

    def test_mix_goes_from_before_to_after(self):
        """바꾸기 전·후를 바꿀 때: 섞는 정도 0이면 처음 그림, 1이면 새 그림, 가운데는 투명도가 그 사이다."""
        out = helpers(f"""
const cols = {json.dumps(COLS)}, nx = 6, ny = 6, a = new Uint8Array(nx * ny).fill(2), c = new Uint8Array(nx * ny).fill(4);
const A = paintPM(a, nx, ny, cols), C = paintPM(c, nx, ny, cols), k = (2 * nx + 2) * 4, px = u => Array.from(mixTo(new Uint8Array(nx * ny * 4), A, C, u).slice(k, k + 4));
const mid = lerpPM(A, C, 0.5);
console.log(JSON.stringify({{ u0: px(0), u1: px(1), half: px(0.5), lerp: Array.from(mixTo(new Uint8Array(nx * ny * 4), mid, mid, 1).slice(k, k + 4)) }}));""")
        self.assertEqual(out["u0"], COLS[2] + [95])
        self.assertEqual(out["u1"], COLS[4] + [160])
        self.assertTrue(95 < out["half"][3] < 160)
        self.assertEqual(out["lerp"], out["half"])  # 섞는 도중에 다른 그림으로 바꿔도 지금 보이는 색에서 이어진다

    def test_building_tint_only_homes_at_level_3_or_more(self):
        """건물은 공장이 아니고 그 칸이 3단계(보통) 이상일 때만 단계 색으로 물든다(첫 화면 3D 지도와 같다)."""
        out = helpers("console.log(JSON.stringify([tintOf(2, 'house'), tintOf(3, 'house'), tintOf(5, 'apartment'), tintOf(5, 'factory'), tintOf(0, 'house')]))")
        self.assertEqual(out[0], 0)
        self.assertAlmostEqual(out[1], 0.25)
        self.assertAlmostEqual(out[2], 0.49)
        self.assertEqual(out[3], 0)
        self.assertEqual(out[4], 0)

    def test_wind_arrow_turns_with_camera(self):
        """북풍(0)은 남쪽으로 분다: 북쪽을 보면 화면 아래(180), 동쪽을 보면 오른쪽(90). 서풍(270)을 동쪽을 보며 보면 위(0)."""
        out = helpers("console.log(JSON.stringify([arrowDeg(0, 0), arrowDeg(0, 90), arrowDeg(270, 0), arrowDeg(270, 90), arrowDeg(90, -45)]))")
        self.assertEqual(out, [180, 90, 90, 0, 315])

    def test_zone_tag_shows_change_only_after(self):
        """동 이름표: 바꾼 뒤를 볼 때 단계가 달라졌으면 '3→2'(낮아짐)·'3→4'(높아짐), 같거나 바꾸기 전을 볼 때는 단계 하나."""
        out = helpers("console.log(JSON.stringify([zoneTag(2, 3, 'after'), zoneTag(4, 3, 'after'), zoneTag(3, 3, 'after'), zoneTag(3, null, 'before')]))")
        self.assertEqual(out[0], {"txt": "3→2", "cls": "dn"})
        self.assertEqual(out[1], {"txt": "3→4", "cls": "up"})
        self.assertEqual(out[2], {"txt": "3", "cls": ""})
        self.assertEqual(out[3], {"txt": "3", "cls": ""})

    def test_changed_and_higher_zones_get_label_first(self):
        """동 이름표는 바꾼 뒤 단계가 달라진 동 → 단계가 높은 동 → 넓은 동 순서로 자리를 잡는다(겹치면 뒤의 동이 비키거나 숨는다)."""
        out = helpers("""
const zl = [1, 3, 1, 2], zb = [1, 3, 2, 2], area = [50, 10, 5, 40];
console.log(JSON.stringify({ after: labelOrder(zl, zb, area), before: labelOrder(zl, null, area), shift: SHIFT }));""")
        self.assertEqual(out["after"], [2, 1, 3, 0])   # 2→1 로 바뀐 동이 먼저, 그다음 3단계, 2단계, 넓은 1단계
        self.assertEqual(out["before"], [1, 3, 0, 2])  # 바꾸기 전: 단계 높은 동부터, 같으면 넓은 동부터
        self.assertEqual(out["shift"][0], [0, 0])      # 먼저 제자리에 두어 본다

    def test_short_site_names_in_3d(self):
        """3D 의 배출원 글자는 짧은 이름(종류와 번호)만 쓴다: 동 이름·공장 수·괄호 설명은 뺀다. 원래 이름의 앞부분이다."""
        line = re.search(r"^const shortName = .*$", SIM, re.M).group(0)
        sites = load(ROOT / "prototype" / "data" / "sim.js")["sites"]
        r = subprocess.run([NODE, "-e", f"{line}\nconsole.log(JSON.stringify({json.dumps([{'label': s['label']} for s in sites], ensure_ascii=False)}.map(shortName)))"],
                           capture_output=True, text=True)
        names = json.loads(r.stdout)
        self.assertEqual(len(names), len(sites))
        for n, s in zip(names, sites):
            self.assertTrue(n and len(n) <= 12 and s["label"].startswith(n), (n, s["label"]))
        self.assertIn("염색산단", names)
        self.assertIn("하수 처리 시설 1", names)

    def test_cell_lookup_matches_simulation_grid(self):
        """3D 는 data.js 격자로 땅을 깔고 시뮬레이션 칸 단계를 덮는다. 두 격자가 같고, 칸 가운데 자리는 그 칸 번호로 돌아온다."""
        D, S = load(ROOT / "prototype" / "data" / "data.js"), load(ROOT / "prototype" / "data" / "sim.js")
        keys = ("x0", "y0", "nx", "ny", "res")
        self.assertEqual({k: D["meta"][k] for k in keys}, {k: S["meta"][k] for k in keys})
        self.assertEqual(len(D["terrain"]), D["meta"]["nx"] * D["meta"]["ny"])
        g = {k: S["meta"][k] for k in keys}
        n = g["nx"] * g["ny"]
        out = helpers(f"""
const g = {json.dumps(g)}, ks = [0, 1, g.nx, {n - 1}, {n // 2 + 7}];
console.log(JSON.stringify({{ got: ks.map(k => cellAt(g, g.x0 + (k % g.nx + 0.5) * g.res, g.y0 + (Math.floor(k / g.nx) + 0.5) * g.res)),
  out: [cellAt(g, g.x0 - 1, g.y0 + 1), cellAt(g, g.x0 + g.nx * g.res + 1, g.y0 + 1), cellAt(g, g.x0 + 1, g.y0 + g.ny * g.res + 1)] }}));""")
        self.assertEqual(out["got"], [0, 1, g["nx"], n - 1, n // 2 + 7])
        self.assertEqual(out["out"], [-1, -1, -1])


class RulesTest(unittest.TestCase):
    def test_same_three_version_as_first_screen(self):
        ver = lambda s: set(re.findall(r"npm/three@([\d.]+)/", s))
        self.assertTrue(ver(SIM))
        self.assertEqual(ver(SIM), ver(INDEX))

    def test_3d_is_the_only_map(self):
        """지도는 3D 하나다(2026-12-15). 평면/3D 바꾸기 단추가 없고, 화면을 열 때 3D 를 불러온다."""
        self.assertIn('await import("/sim3d.js")', SIM)
        self.assertNotIn('src="/sim3d.js"', SIM)
        self.assertNotIn('id="viewMode"', SIM)
        self.assertIn('let view = "3d"', SIM)
        self.assertIn("open3d();\nloadLive();", SIM)

    def test_home_view_tilted_with_every_dong_name(self):
        """처음 보기(2026-12-15 이찬영 요청): 3D 가 잘 보이게 북쪽이 위로 오게 살짝 기울이고, 동 이름표 자리를 모두 담는 거리와 가운데를 찾는다."""
        self.assertIn("const TILT = 0.6, HOME_PAD = [46, 30, 46, 12];", JS3D)
        self.assertIn("DIR = new THREE.Vector3(0, Math.cos(TILT), Math.sin(TILT))", JS3D)  # 남쪽에서 북쪽을 본다(북쪽 위)
        self.assertIn("const HP = Z.map(L => new THREE.Vector3(L.x, L.z, -L.y))", JS3D)    # 이름표 자리(동마다 하나)
        self.assertIn("if (a >= lx0 && b <= lx1 && c >= ly0 && e <= ly1) hi = d; else lo = d;", JS3D)
        self.assertNotIn("focus: VB", SIM)
        self.assertNotIn("phi = 0.001", JS3D)
        self.assertIn("if (grew && atHome) home();", JS3D)  # 칸 크기가 바뀌면 처음 보기를 다시 잡는다(움직인 뒤에는 그대로)

    def test_draws_the_same_levels_as_the_flat_map(self):
        """3D 도 평면 지도와 같은 칸 단계(R)를 받는다. 3D 쪽에는 농도·단계 계산이 없다."""
        self.assertIn("drawView(m, resOf(m), t);", SIM)  # 지도마다 그 지도의 계산 결과(바꾸기 전·바꾼 뒤)
        self.assertIn('if (view === "3d" && m.v3) m.v3.show(frame3d(m.mode, R, t, cf)); else drawMap(m, R, t, cf);', SIM)  # 잔잔한 시각도 같은 그림(cf)
        self.assertIn("lv: cf ? cf.g : R.lv, mode, zl: R.zl.map(disp), zb: after ? BEFORE[sel].zl.map(disp) : null", SIM)
        self.assertIn("const cells = cf ? cf.g : R.lv;", SIM)
        for w in ("ouAt", "levelsOf", "fieldsOf", "ouEdges", "SUMGIL_SIM", "SUMGIL_DATA"):
            self.assertFalse(w in JS3D, f"sim3d.js 에 {w} 가 있다")

    def test_index_html_not_used(self):
        """첫 화면 3D 지도(index.html)는 끼워 넣지도, 불러오지도 않는다(2026-12-13 결정)."""
        self.assertNotIn("index.html?", SIM)
        self.assertNotIn("<iframe", SIM)
        code = re.sub(r"(^|\s)//.*", "", JS3D)  # 설명(//) 밖의 코드에서는 쓰지 않는다
        self.assertFalse("index.html" in code, "sim3d.js 코드가 index.html 을 쓴다")
        self.assertEqual(re.findall(r'from "([^"]+)"', code), ["three", "three/addons/controls/OrbitControls.js"])

    def test_nothing_sent_or_saved(self):
        for w in ("fetch(", "localStorage", "sessionStorage", "XMLHttpRequest", "sendBeacon", "WebSocket", "indexedDB", "document.cookie"):
            self.assertFalse(w in JS3D, f"sim3d.js 에 {w} 가 있다")

    def test_marked_as_assumption(self):
        self.assertIn('<span class="tag virt">가정</span>', JS3D)
        self.assertIn("땅 높이 1.3배 · 건물은 상자 · 가정", JS3D)
        self.assertIn("건물은 층수로 어림한 높이의 상자예요(가정)", SIM)
        self.assertIn("계산한 칸 단계를 땅 위에 칠한 그림이에요(새로 계산하지 않아요)", SIM)

    def test_pick_place_on_inset(self):
        """배출원 자리 고르기(2026-12-15 이찬영 요청): 바꾼 뒤 지도 작은 그림(염색산단 둘레)을 눌러서 고른다. 그 네모 안에만 놓는다.
        큰 3D 지도를 눌러서는 놓지 않는다(3D 를 못 열면 평면 지도를 눌러 고른다)."""
        self.assertIn("const g = v3.pickAt(e.clientX, e.clientY);", SIM)
        self.assertIn("if (picking) return;", SIM)
        self.assertIn("AFTER_MAP.v3.onPick((x, y) => placeAt(x, y));", SIM)
        self.assertIn("if (AFTER_MAP.v3) AFTER_MAP.v3.setPicking(!!picking);", SIM)
        self.assertIn('MAPS.forEach(m => m.wrap.classList.toggle("picking", !!picking && !m.v3));', SIM)
        self.assertIn("if (u >= 0 && u <= 1 && v >= 0 && v <= 1) pickCb(inset.x0 + u * (inset.x1 - inset.x0), inset.y1 - v * (inset.y1 - inset.y0));", JS3D)
        self.assertIn(".v3.picking .in3 { width: clamp(170px, 46%, 330px); pointer-events: auto; cursor: crosshair;", SIM)  # 고르는 동안 크게
        self.assertIn("Math.hypot(e.clientX - pdown[0], e.clientY - pdown[1]) > 5", SIM)
        self.assertIn("ray.intersectObject(ground, false)", JS3D)
        self.assertNotIn('setView("flat")', SIM)
        self.assertEqual(SIM.count("startPick({"), 2)  # 「옮기기」, 「지도에서 새 배출원 놓기」

    def test_dong_table_and_map_linked(self):
        """동별 표의 동 이름을 누르거나 3D 지도의 동을 누르면 같은 동을 고른다: 두 지도에 그 동 테두리를 긋고 그 동으로 다가가며, 표는 그 줄을 칠한다."""
        self.assertIn('$("tbl").addEventListener("click", e => { const b = e.target.closest(".zbtn"); if (b) setSel(+b.dataset.z); });', SIM)
        self.assertIn("setSel(z == null ? selZ : z, z != null);", SIM)  # 지도에서 동 밖을 누르면 풀린다
        self.assertIn("MAPS.forEach(m => { if (m.v3) m.v3.selectZone(selZ, fly && m === AFTER_MAP); });", SIM)  # 다가가기는 한 지도만, 다른 지도는 따라온다
        self.assertIn("function selectZone(i, go = true) {", JS3D)
        self.assertIn("selectZone,", JS3D)
        self.assertIn('controls.addEventListener("start", () => { fly = null; atHome = false; });', JS3D)  # 끌면 다가가기를 멈추고, 처음 보기에서 벗어난다

    def test_play_button(self):
        """재생: 그래프의 시각을 2초에 한 칸씩 넘기고, 그래프에서 시각을 고르거나 자리 고르기를 시작하면 멈춘다."""
        self.assertIn('id="play"', SIM)
        self.assertIn("const PLAY_MS = 2000;", SIM)
        self.assertIn("stopPlay(); sel = +c.dataset.h;", SIM)
        self.assertIn("stopPlay(); picking = p;", SIM)

    def test_falls_back_to_flat_when_3d_fails(self):
        self.assertIn("3D 지도를 열지 못했어요", SIM)
        self.assertIn('view = "flat"; MAPS.forEach(m => m.wrap.classList.remove("is3d"));', SIM)

    def test_no_absolute_words_or_business_names(self):
        for w in ("무조건", "100%", "확실히", "보장", "의심 후보"):
            self.assertFalse(w in JS3D, f"sim3d.js 에 {w} 가 있다")

    def test_level_colors_come_from_levels_css(self):
        """3D 색은 단계 색 한 곳(levels.css 의 --l1~--l5)에서 읽는다. 색 값을 따로 적지 않는다."""
        self.assertIn("css(`--l${l}`)", JS3D)
        self.assertIsNone(re.search(r"(?i)fce878|f1a852|e66024|b12e30|6d1a6a", JS3D))


if __name__ == "__main__":
    unittest.main()

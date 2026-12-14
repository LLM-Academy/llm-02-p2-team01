"""3D 지도 냄새 색이 동마다 서버 예보 단계(이름표·옆 칸)와 맞는지 본다(prototype/index.html fitModel · fitCells · fillGaps).

- 센서로 묽히기(damp)는 서버만 동 단위로 하고 지도는 다시 하지 않는다. 센서 줄기(배출원 → 센서 → 바람 아래쪽)는 그리되 동 서버 단계를 넘지 않는다.
- 제보 반영된 동은 제보 자리를 지나는 줄기(바람 위쪽 실제 배출원 → 제보 자리 → 바람 아래쪽)로 그린다. 이을 배출원이 없으면 제보 자리 둘레만 한 단계 올린다.
- 확산 그림(바람 흐름 모양)을 동마다 (서버 단계 − 그 동 확산 단계)만큼 올리거나 내리고, 어느 칸도 그 동 서버 단계를 넘지 않는다.
- 동 구역에서 뺀 산업단지·하천 칸은 가장 가까운 예보 동을 따른다(염색산단 공장 155곳 중 152곳이 이 칸에 있다).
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
HTML = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")
NODE = shutil.which("node") or next((p for p in [os.path.expanduser("~/.local/node/bin/node")] if os.path.exists(p)), None)


def body(name: str) -> str:
    """index.html 의 function name(...) { ... } 한 덩어리."""
    i = HTML.index(f"function {name}(")
    return HTML[i:HTML.index("\n}\n", i) + 3]


def line(name: str) -> str:
    """const name = ... 한 줄."""
    m = re.search(rf"^const {name} = .*$", HTML, re.M)
    assert m, name
    return m.group(0) + "\n"


def run_js(case: unittest.TestCase, src: str):
    r = subprocess.run([NODE, "-e", src], capture_output=True, text=True)
    case.assertEqual(r.returncode, 0, r.stderr)
    return json.loads(r.stdout)


class NoMapSideCorrection(unittest.TestCase):
    def test_map_does_not_recompute_sensor_damp(self):
        for gone in ("dampRatio", "DAMP_REACH", "function zoneGrid("):
            self.assertNotIn(gone, HTML)
        fit = body("fitModel")
        self.assertIn("aiBase(id, i)", fit)  # 제보 반영 전 서버 단계
        self.assertIn("zoneLevel(key, id)", fit)  # 그 동 확산 단계
        self.assertIn("fillGaps(lim, off);", fit)

    def test_sensor_stem_is_kept_and_stays_inside_the_zone_level(self):
        fit = body("fitModel")
        self.assertIn("if (m >= SENSOR_HIT && (a.xy || []).length) stems.push(stemPlan(a.xy, m, wind, rise));", fit)
        self.assertLess(fit.index("fitCells(f, f.ou, lim, off, spot)"), fit.index("stems.forEach(st => paintStem(g, st, wind));"))
        self.assertLess(fit.index("stems.forEach(st => paintStem(g, st, wind));"), fit.index("if (g[c] > cap) g[c] = cap;"))  # 줄기도 동 서버 단계를 넘지 않는다
        self.assertIn("upwindVent(p, wd, night)", body("stemPlan"))  # 바람 위쪽 실제 배출원 → 센서
        self.assertIn("carryVal(ouLow(m), p, x, y, wd, night)", body("paintStem"))  # 센서 너머는 서버 carry 와 같은 실제 바람 방향

    def test_server_base_level_is_kept_per_hour(self):
        self.assertIn("byBase: Object.fromEntries(z.hours.map(h => [+KST_H.format(new Date(h.target_at)), h.base_risk])),", HTML)


@unittest.skipUnless(NODE, "node 가 없어 지도 칸 맞추기 계산 확인을 건너뛴다")
class FitCells(unittest.TestCase):
    def fit(self, f, lim, off, ou=None, spot=None):
        n = len(f)
        src = (line("OU_BAND") + line("lvPos") + line("posOU") + body("fitCells") +
               f"const g = fitCells(Uint8Array.from({json.dumps(f)}), {json.dumps(ou) if ou else 'null'}, Uint8Array.from({json.dumps(lim)}), "
               f"Int8Array.from({json.dumps(off)}), Uint8Array.from({json.dumps(spot or [0] * n)}));\n"
               "console.log(JSON.stringify([[...g], g.ou ? [...g.ou] : null]));")
        return run_js(self, src)

    def test_cells_never_go_above_the_zone_level(self):
        g, _ = self.fit([5, 4, 3, 2], [3, 3, 3, 3], [0, 0, 0, 0])
        self.assertEqual(g, [3, 3, 3, 2])

    def test_zone_lowered_by_the_server_drops_its_flow(self):
        # 서버가 확산보다 한 단계 낮게 냈으면(센서 동 실측 등) 그 동 흐름 칸이 한 단계씩 내려간다
        g, _ = self.fit([2, 3, 4], [1, 2, 3], [-1, -1, -1], ou=[5.0, 12.0, 17.0])
        self.assertEqual(g, [1, 2, 3])

    def test_zone_raised_by_the_server_lifts_only_its_flow(self):
        # 올릴 때는 흐름이 있는 칸만(0.03 OU 아래는 흐름이 없다고 본다), 그 동 서버 단계까지만
        g, _ = self.fit([1, 2, 0, 0], [3, 3, 3, 3], [1, 1, 2, 2], ou=[0.5, 3.0, 0.1, 0.01])
        self.assertEqual(g, [2, 3, 2, 0])

    def test_cells_without_a_forecast_are_left_alone(self):
        g, _ = self.fit([5, 0], [9, 9], [0, 0])
        self.assertEqual(g, [5, 0])

    def test_report_spot_adds_one_level_only_there(self):
        g, _ = self.fit([0, 2, 2], [2, 2, 2], [0, 0, 0], ou=[0.0, 3.0, 3.0], spot=[1, 1, 0])
        self.assertEqual(g, [2, 3, 2])

    def test_moved_cells_keep_their_place_inside_the_level(self):
        # 1단계 한가운데(0.3~1 OU 의 로그 가운데) 칸을 2단계로 올리면 2단계(1~10 OU)의 로그 가운데(약 3.16 OU)로 칠한다
        g, ou = self.fit([1], [2], [1], ou=[(0.3 * 1.0) ** 0.5])
        self.assertEqual(g, [2])
        self.assertAlmostEqual(ou[0], 10 ** 0.5, places=2)


@unittest.skipUnless(NODE, "node 가 없어 동 구역 밖 칸 계산 확인을 건너뛴다")
class FillGaps(unittest.TestCase):
    def fill(self, lim, off, gap):
        src = (f"const NX = {len(lim)}, NY = 1;\n" + line("GAP_REACH") + f"let gapMask = Uint8Array.from({json.dumps(gap)});\n" + body("fillGaps") +
               f"const lim = Uint8Array.from({json.dumps(lim)}), off = Int8Array.from({json.dumps(off)});\n"
               "fillGaps(lim, off); console.log(JSON.stringify([[...lim], [...off]]));")
        return run_js(self, src)

    def test_park_and_river_cells_follow_the_nearest_forecast_zone(self):
        lim, off = self.fill([2, 9, 9, 9, 9, 1], [-1, 0, 0, 0, 0, 2], [0, 1, 1, 1, 1, 0])
        self.assertEqual(lim, [2, 2, 2, 1, 1, 1])
        self.assertEqual(off, [-1, -1, -1, 2, 2, 2])

    def test_gaps_do_not_spill_into_zones_without_a_forecast(self):
        # 예보가 없는 이웃 동(동 구역 안, lim 9) 칸은 바꾸지 않는다
        lim, _ = self.fill([2, 9, 9], [0, 0, 0], [0, 1, 0])
        self.assertEqual(lim, [2, 2, 9])


@unittest.skipUnless(NODE, "node 가 없어 제보 자리 줄기 계산 확인을 건너뛴다")
class ReportStem(unittest.TestCase):
    """동 하나(가로 한 줄 100칸, 칸 40m)에 제보 자리(x=2000m)가 있고, 서버가 제보 반영으로 1단계를 3단계로 올린 경우."""

    def run_fit(self, vents, wd, ws):
        src = ("const NX = 100, NY = 1, cellX = c => c * 40, cellY = () => 0, cellOf = x => Math.round(x / 40);\n"
               f"const VENTS = {json.dumps(vents)}, wind = {{ wd: {wd}, ws: {ws}, night: false }};\n"
               "const cells = [...Array(NX).keys()], D = { zones: [{ id: 'z' }] }, AI = { z: { sensor: false } }, SPOT_XY = { z: [[2000, 0]] };\n"
               "const forecastZones = () => [['z', cells]], aiBase = () => 1, aiLevel = () => 3, zoneLevel = () => 0, fillGaps = () => {}, tlWind = () => wind;\n"
               "const zoneOf = () => D.zones[0], zoneCells = () => cells;\n"
               + line("SPOT_R") + line("RISE_R") + line("ventsNear") + line("CARRY_CALM") + line("ouLow") + line("carrySigma") + body("carryDecay") + line("carryVal")
               + body("upwindVent") + line("OU_BAND") + line("lvPos") + line("posOU") + body("fitCells") + body("stemPlan") + body("paintStem") + body("fitModel") +
               "const g = fitModel(new Uint8Array(NX), 'k', 0, new Set(['z']));\n"
               "console.log(JSON.stringify([[...g], g.rise.map(q => q[1])]));")
        return run_js(self, src)

    def test_stem_runs_from_the_upwind_source_through_the_report_spot(self):
        g, rise = self.run_fit([[0, 0]], 270, 2.0)  # 서풍: 서쪽 2km 의 실제 배출원 → 제보 자리 → 동쪽
        self.assertEqual(g[50], 3)  # 제보 자리는 제보 반영 뒤 서버 단계
        self.assertTrue(all(v == 3 for v in g[1:51]))  # 배출원 쪽은 더 짙지만 그 동 서버 단계(3)까지만
        self.assertTrue(all(a >= b for a, b in zip(g[50:], g[51:])))  # 제보 자리 너머는 바람 아래쪽으로 묽어진다
        self.assertLess(g[99], 3)
        self.assertEqual(max(g), 3)
        self.assertEqual(rise, [])

    def test_spot_is_raised_by_one_level_when_no_source_is_upwind(self):
        g, _ = self.run_fit([[0, 0]], 90, 2.0)  # 동풍: 바람 위쪽(동쪽)에 배출원이 없다
        self.assertEqual([c for c, v in enumerate(g) if v], [48, 49, 50, 51, 52])  # 제보 자리 둘레 100m 칸만
        self.assertEqual(set(g[48:53]), {2})  # 1단계 → 2단계

    def test_calm_wind_lifts_the_nearby_source_instead_of_a_stem(self):
        g, rise = self.run_fit([[1800, 0]], 270, 0.1)  # 고요: 제보 자리 500m 안의 실제 배출원이 피어오른다
        self.assertEqual(rise, [3])
        self.assertEqual(max(g), 0)


if __name__ == "__main__":
    unittest.main()

"""계산 범위를 서쪽(다사읍)·북쪽으로 넓힌 뒤(2026-12-13)의 약속.

- 원자료 칸(geo_local.RAW_PARTS)이 계산 범위를 빈틈·겹침 없이 덮는다.
- 칸마다 둘레를 조금 더 받아 두 칸에 함께 든 건물은 한 번만 세운다(bldg_filter.load_buildings).
- 학습·검증 스크립트(train_forecast_model)와 화면이 직사각형 격자(x0·y0·nx·ny)를 같은 규칙으로 읽는다. 그 전 정사각형 자료도 읽는다.
- 만들어 둔 화면 자료(data.js, nearby.js, sim.js, buildings.bin)가 같은 격자·같은 원점을 쓴다.
"""
import csv
import json
import re
import struct
import sys
import tempfile
import unittest
from pathlib import Path

import shapely
from shapely.geometry import box, mapping, Polygon
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bldg_filter as BF  # noqa: E402
import geo_local as G  # noqa: E402
import train_forecast_model as T  # noqa: E402

DATA = ROOT / "prototype" / "data"


def load_js(name):
    t = (DATA / name).read_text(encoding="utf-8")
    return json.loads(t[t.index("{"):t.rindex("}") + 1])


class Parts(unittest.TestCase):
    def test_parts_cover_the_range_without_gaps_or_overlaps(self):
        whole = box(*G.box())
        parts = [box(*b) for b in G.RAW_PARTS.values()]
        self.assertAlmostEqual(unary_union(parts).symmetric_difference(whole).area, 0.0, places=3)
        for i, a in enumerate(parts):
            for b in parts[:i]:
                self.assertAlmostEqual(a.intersection(b).area, 0.0, places=3)
        self.assertEqual(G.RAW_PARTS["main"], (-4000.0, -4000.0, 4000.0, 4000.0))  # 서구 쪽 원자료는 예전 범위 그대로 다시 받지 않는다

    def test_grid_sizes(self):
        self.assertEqual(G.size(G.RES), (800, 480))
        self.assertEqual(G.size(G.OUT_RES), (400, 240))
        xs, ys = G.grid(G.OUT_RES)
        self.assertEqual((len(xs), len(ys)), (400, 240))
        self.assertAlmostEqual(xs[0], G.X0 + G.OUT_RES / 2)
        self.assertAlmostEqual(ys[-1], G.Y1 - G.OUT_RES / 2)


def square(x, y, half=5.0):
    lon, lat = G.to_lonlat([x - half, x + half, x + half, x - half], [y - half, y - half, y + half, y + half])
    return {"type": "Feature", "properties": {"at": [x, y]},
            "geometry": mapping(Polygon(list(zip(map(float, lon), map(float, lat)))))}


class OwnerBox(unittest.TestCase):
    """두 칸이 맞닿은 곳(x = -4,000m)의 건물은 두 원자료에 함께 들어 있다. 무게중심이 든 칸의 것만 남긴다."""

    def load(self, parts):
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for name, pts in parts:
                p = Path(d) / f"{name}.geojson"
                p.write_text(json.dumps({"type": "FeatureCollection", "features": [square(x, y) for x, y in pts]}))
                paths.append((name, p))
            return [tuple(f["properties"]["at"]) for f in BF.load_buildings(paths)]

    def test_shared_edge_building_is_kept_once(self):
        both = [(-3990.0, 0.0), (-4010.0, 0.0)]  # 서구 쪽 칸 안, 다사읍 쪽 칸 안
        got = self.load([("main", both), ("dasa", both)])
        self.assertEqual(sorted(got), sorted(both))

    def test_outer_edge_keeps_buildings_just_outside(self):
        x1 = G.box()[2]
        got = self.load([("main", [(x1 + 50.0, 0.0), (x1 + 150.0, 0.0)])])
        self.assertEqual(got, [(x1 + 50.0, 0.0)])  # 바깥 끝에 걸친 건물(100m 안)은 남기고 그보다 먼 것은 뺀다


class GridRead(unittest.TestCase):
    def test_rectangular_meta(self):
        grid = T.grid_of({"x0": -12000.0, "y0": -4000.0, "nx": 400, "ny": 240, "res": 40.0})
        self.assertEqual(grid, (-12000.0, -4000.0, 400, 240, 40.0))
        self.assertEqual(T.cell_of(0.0, 0.0, grid), (300, 100))
        self.assertIsNone(T.cell_of(-11990.0, 0.0, grid))   # 맨 가장자리 칸은 둘레 3×3을 못 읽어 뺀다
        self.assertIsNone(T.cell_of(5000.0, 0.0, grid))     # 범위 밖

    def test_old_square_meta_reads_the_same_cells(self):
        grid = T.grid_of({"L": 8000.0, "n": 200, "res": 40.0})
        self.assertEqual(grid, (-4000.0, -4000.0, 200, 200, 40.0))
        for x, y in [(0.0, 0.0), (-3210.5, 1499.9), (2999.0, -2001.0)]:
            self.assertEqual(T.cell_of(x, y, grid), (int((x + 4000) / 40), int((y + 4000) / 40)))  # 예전 계산과 같다

    def test_unrle_rows_and_columns(self):
        a = T.unrle("1c,2c", 3, 8)  # 3열 × 8행, 앞 12칸 1단계, 뒤 12칸 2단계
        self.assertEqual(a.shape, (8, 3))
        self.assertEqual((int(a[0, 0]), int(a[3, 2]), int(a[4, 0]), int(a[7, 2])), (1, 1, 2, 2))
        self.assertEqual(T.unrle("1g", 4).shape, (4, 4))  # 행 수를 안 주면 정사각형으로 본다(옛 호출)

    @unittest.skipUnless((DATA / "data.js").exists(), "data.js 없음")
    def test_sensor_cells_sit_on_the_sensor(self):
        D = load_js("data.js")
        grid = T.grid_of(D["meta"])
        x0, y0, nx, ny, res = grid
        k = next(iter(D["frames"]))
        self.assertEqual(T.unrle(D["frames"][k], nx, ny).shape, (ny, nx))
        path = ROOT / "data" / "raw" / "odor_sensor" / "nodes.csv"
        if not path.exists():
            self.skipTest("센서 위치 자료 없음")
        with open(path, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        found = 0
        for r in rows:
            x, y = G.to_local(float(r["lon"]), float(r["lat"]))
            cell = T.cell_of(float(x), float(y), grid)
            if cell:
                found += 1
                cx, cy = x0 + (cell[0] + 0.5) * res, y0 + (cell[1] + 0.5) * res
                self.assertLessEqual(max(abs(cx - x), abs(cy - y)), res / 2 + 1e-6, r["node"])  # 센서가 든 칸
        self.assertGreater(found, 0)


@unittest.skipUnless((DATA / "data.js").exists(), "화면 자료 없음")
class ScreenData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.D = load_js("data.js")
        cls.meta = cls.D["meta"]

    def test_data_grid_is_the_range(self):
        m = self.meta
        self.assertEqual((m["x0"], m["y0"], m["nx"], m["ny"], m["res"]), (G.X0, G.Y0, *G.size(G.OUT_RES), G.OUT_RES))
        self.assertNotIn("L", m)
        self.assertEqual(len(self.D["terrain"]), m["nx"] * m["ny"])

    def test_nearby_and_sim_use_the_same_grid(self):
        nb = load_js("nearby.js")["meta"]
        self.assertEqual((nb["nx"], nb["ny"]), (self.meta["nx"], self.meta["ny"]))
        if (DATA / "sim.js").exists():
            sm = load_js("sim.js")["meta"]
            self.assertEqual((sm["x0"], sm["y0"], sm["nx"], sm["ny"]), (self.meta["x0"], self.meta["y0"], self.meta["nx"], self.meta["ny"]))
            self.assertEqual(sm["dataGenerated"], self.meta["generated"])

    def test_buildings_bin_is_relative_to_the_range_centre(self):
        """화면(index.html)은 바닥 모양 좌표에 계산 범위 가운데(CX, CY)를 더한다. 더한 값이 범위 안이어야 한다."""
        path = DATA / "buildings.bin"
        if not path.exists():
            self.skipTest("buildings.bin 없음")
        b = path.read_bytes()
        n = struct.unpack_from("<I", b, 0)[0]
        self.assertEqual(n, len(self.D["buildings"]))
        m = self.meta
        cx, cy = m["x0"] + m["nx"] * m["res"] / 2, m["y0"] + m["ny"] * m["res"] / 2
        o, lo, hi = 4, [1e9, 1e9], [-1e9, -1e9]
        for _ in range(n):
            k = struct.unpack_from("<H", b, o)[0]; o += 2
            for j in range(k):
                x, y = struct.unpack_from("<hh", b, o + j * 4)
                x, y = x / 4 + cx, y / 4 + cy
                lo = [min(lo[0], x), min(lo[1], y)]; hi = [max(hi[0], x), max(hi[1], y)]
            o += k * 4
        x0, y0, x1, y1 = G.box()
        pad = 400  # 바깥 끝에 걸친 건물(무게중심 100m 안)의 모서리
        self.assertTrue(x0 - pad <= lo[0] and y0 - pad <= lo[1] and hi[0] <= x1 + pad and hi[1] <= y1 + pad, (lo, hi))
        self.assertLess(lo[0], -4000)  # 다사읍 쪽 건물도 들어 있다
        self.assertGreater(hi[1], 4000)  # 북쪽 건물도 들어 있다

    def test_screen_reads_the_rectangular_grid(self):
        html = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")
        self.assertIn("D.meta.nx ? [D.meta.x0, D.meta.y0, D.meta.nx, D.meta.ny]", html)
        self.assertIn("dv.getInt16(o, true) / U + CX", html)            # buildings.bin 은 범위 가운데 기준
        self.assertIn("SUMGIL_NEARBY.meta.nx === NX && window.SUMGIL_NEARBY.meta.ny === NY", html)  # 이웃 동·리 이름표 격자가 같을 때만
        for gone in ("tile_dasa", "SUMGIL_TILES", "NG * NG"):
            self.assertNotIn(gone, html)
        self.assertIsNone(re.search(r"(?<![\w.])L / 2", html))  # 정사각형 한 변(L)으로 하던 계산이 남지 않았다
        sim = (ROOT / "prototype" / "screens" / "public" / "sim.html").read_text(encoding="utf-8")
        self.assertIn("S.meta.nx ? [S.meta.x0, S.meta.y0, S.meta.nx, S.meta.ny]", sim)


if __name__ == "__main__":
    unittest.main()

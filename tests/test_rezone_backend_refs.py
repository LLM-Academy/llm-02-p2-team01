"""동 구역만 바꾸는 도구(scripts/rezone_backend_refs.py) 테스트. 가짜 지리로 계산만 본다(서버 파일은 읽지 않는다).

실행: .venv/bin/python -m unittest discover -s tests
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.forecast import frame_key  # noqa: E402
from scripts import geo_local as G  # noqa: E402
from scripts import rezone_backend_refs as R  # noqa: E402
from scripts.live_server import DIRS, SPEEDS  # noqa: E402

SQ = lambda x0, y0, x1, y1: [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]  # noqa: E731
# 가: 구멍이 하나 있고, 강 건너 떨어진 덩어리(more)가 하나 있는 동. 나: 덩어리 하나
ZONES = [{"id": "27170610", "name": "가", "poly": SQ(0, 0, 1000, 1000), "holes": [SQ(400, 400, 600, 600)], "more": [SQ(2000, 0, 2300, 300)]},
         {"id": "27170675", "name": "나", "poly": SQ(0, -1000, 1000, 0), "holes": [], "more": []}]
KEYS = [frame_key(d, s, p) for d in DIRS for s in SPEEDS for p in ("day", "night")]
DATA = {"zones": ZONES, "park": SQ(2400, 0, 2600, 300),
        "zoneLevels": {k: {"27170610": 3, "27170675": 1} for k in KEYS} | {"d0_s1.0_day_b0_t0": {"27170610": 5, "27170675": 5}},
        "zoneSources": {k: {"27170610": [60, 40, 0, 0, 0]} for k in KEYS}}


class ZoneGeomTest(unittest.TestCase):
    def test_reads_holes_and_far_pieces(self):
        g = R.zone_geom(ZONES[0])
        self.assertAlmostEqual(g.area, 1000 * 1000 - 200 * 200 + 300 * 300)
        from shapely.geometry import Point
        self.assertTrue(g.contains(Point(100, 100)))
        self.assertFalse(g.contains(Point(500, 500)))    # 구멍 안은 동이 아니다
        self.assertTrue(g.contains(Point(2100, 100)))    # 떨어진 덩어리도 그 동이다
        self.assertFalse(g.contains(Point(1500, 100)))


class RezoneModelTest(unittest.TestCase):
    def setUp(self):
        self.old = {"label": "x", "edges": [0.1, 0.2, 0.3, 0.4], "features": ["diff_lv"], "trees": [{"tree_index": 0}],
                    "zones": [{"id": "27170103", "park_km": 9.9}], "zone_levels": {"old": {}}, "zone_sources": {"old": {}}}
        self.new = R.rezone_model(self.old, DATA, nearby=[])

    def test_only_zone_parts_change(self):
        for k in ("label", "edges", "features", "trees"):
            self.assertEqual(self.new[k], self.old[k], k)
        self.assertEqual([z["id"] for z in self.new["zones"]], ["27170610", "27170675"])
        self.assertEqual(self.old["zones"], [{"id": "27170103", "park_km": 9.9}])  # 넘겨받은 것은 바꾸지 않는다

    def test_uses_the_48_default_conditions(self):
        self.assertEqual(sorted(self.new["zone_levels"]), sorted(KEYS))  # 건물·지형을 켠 기본 조건만(서버가 읽는 이름)
        self.assertEqual(len(KEYS), 48)
        self.assertEqual(self.new["zone_levels"][KEYS[0]], {"27170610": 3, "27170675": 1})
        self.assertEqual(sorted(self.new["zone_sources"]), sorted(KEYS))

    def test_park_distance_uses_the_nearest_piece(self):
        km = {z["id"]: z["park_km"] for z in self.new["zones"]}
        self.assertEqual(km["27170610"], 0.1)            # 떨어진 덩어리(x 2000~2300)에서 산단(x 2400)까지 100m. 큰 덩어리만 보면 1.4km
        self.assertEqual(km["27170675"], 1.4)


class RezoneSensorsTest(unittest.TestCase):
    def nodes_csv(self, rows) -> Path:
        d = Path(tempfile.mkdtemp())
        p = d / "nodes.csv"
        lines = ["node,lon,lat"]
        for node, x, y in rows:
            lon, lat = G.to_lonlat(x, y)
            lines.append(f"{node},{float(lon):.7f},{float(lat):.7f}")
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.addCleanup(lambda: (p.unlink(), d.rmdir()))
        return p

    def test_moves_sensors_to_the_new_dongs(self):
        ref = {"rule": "r", "nodes": {"9": {"zone_id": "27170103", "cuts": {"NH₃": 1.5}}, "14": {"zone_id": "27170105", "cuts": {"TVOC": 2.0}},
                                      "30": {"zone_id": "27170103", "cuts": {}}}}
        csv_path = self.nodes_csv([("9", 100, 100), ("14", 500, -500), ("18", 2100, 100), ("30", 500, 500), ("40", 5000, 5000)])
        new, gone, added = R.rezone_sensors(ref, DATA, csv_path)
        self.assertEqual(new["rule"], "r")
        self.assertEqual(new["nodes"]["9"], {"zone_id": "27170610", "cuts": {"NH₃": 1.5}})   # 기준값은 그대로, 동만 바뀐다
        self.assertEqual(new["nodes"]["14"]["zone_id"], "27170675")
        self.assertEqual(gone, ["30"])                    # 구멍(산단) 안에 있어 어느 동에도 들지 않는다
        self.assertNotIn("30", new["nodes"])
        self.assertEqual(added, ["18"])                   # 떨어진 덩어리 안: 기준값이 없어 넣지 않고 알려만 준다
        self.assertNotIn("18", new["nodes"])
        self.assertEqual(ref["nodes"]["9"]["zone_id"], "27170103")  # 넘겨받은 것은 바꾸지 않는다


if __name__ == "__main__":
    unittest.main()


class ZoneRowTest(unittest.TestCase):
    def test_points_cover_every_piece(self):
        """서버가 바람 따라 냄새를 옮길 때 쓰는 둘레 점이 떨어진 덩어리에도 찍힌다."""
        from shapely.geometry import Polygon
        row = R.zone_row(ZONES[0], Polygon(DATA["park"]))
        self.assertEqual(row["pts"][0], row["xy"])
        self.assertTrue(any(x >= 2000 for x, _ in row["pts"][1:]))   # 강 건너 덩어리(x 2000~2300)
        self.assertTrue(any(x <= 1000 for x, _ in row["pts"][1:]))
        self.assertIn("pts", R.rezone_model({"zones": []}, DATA, nearby=[])["zones"][0])  # 동 번호만 바꿔도 점이 사라지지 않는다


class AddNearbyTest(unittest.TestCase):
    def test_nearby_gets_95th_percentile_level_and_points(self):
        # 4×4 격자(칸 10m, 범위 40m). 이웃 동은 아래 두 줄(칸 8~15), 그 칸의 단계는 0 일곱 칸과 3 한 칸
        frame = "08,31,07"  # 0 이 8칸, 3 이 1칸, 0 이 7칸 (36진수 개수)
        data = {"meta": {"n": 4, "res": 10, "L": 40}, "frames": {"k": frame}}
        zones, levels = [{"id": "a"}], {"k": {"a": 2}}
        R.add_nearby(zones, levels, data, R.Polygon(SQ(100, 100, 110, 110)), [{"id": "nb", "cells": [8, 8]}, {"id": "a", "cells": [0, 1]}])
        self.assertEqual([z["id"] for z in zones], ["a", "nb"])  # 이미 있는 동은 다시 넣지 않는다
        self.assertEqual(levels["k"], {"a": 2, "nb": 1})  # 95번째 백분위수: 0 일곱 칸 + 3 한 칸 → 1.95 → 1(소수 버림)
        nb = zones[1]
        self.assertTrue(nb["nearby"])
        self.assertEqual(nb["xy"], [0, 10])  # 아래 두 줄 칸 가운데의 평균
        self.assertGreater(len(nb["pts"]), 1)


class RezoneHomesTest(unittest.TestCase):
    def test_only_split_zones_with_coordinates(self):
        from scripts import rezone_homes as H
        zones = [(z["id"], R.zone_geom(z)) for z in ZONES]
        lon, lat = G.to_lonlat(100, 100)
        rows = [{"id": "a", "home_zone_id": "27170103", "home_lat": lat, "home_lon": lon},      # 평리동(나뉨) → 좌표로
                {"id": "b", "home_zone_id": "27170103", "home_lat": None, "home_lon": None},    # 좌표 없음 → 그대로
                {"id": "c", "home_zone_id": "27170675", "home_lat": lat, "home_lon": lon}]      # 이미 새 동 → 그대로
        self.assertEqual(H.plan(rows, zones), [("a", "27170103", "27170610")])
        far = G.to_lonlat(-5000, -5000)
        self.assertEqual(H.plan([{**rows[0], "home_lon": far[0], "home_lat": far[1]}], zones), [("a", "27170103", None)])  # 예보 밖

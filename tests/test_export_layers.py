"""도로·녹지 화면 자료(prototype/data/layers.js) 만들기 도우미 테스트.

실행: .venv/bin/python -m unittest discover -s tests
원자료(data/raw/layers/)가 없어도 도는 것만 둔다.
"""
import json
import sys
import unittest
from pathlib import Path

from shapely.geometry import LineString, Polygon

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import export_layers as E  # noqa: E402


class RoadClass(unittest.TestCase):
    def test_expressways_are_class_0_even_on_slow_ramps(self):
        self.assertEqual(E.road_class({"rd_rank_h": "고속국도", "max_spd": "100"}), 0)
        self.assertEqual(E.road_class({"rd_rank_h": "도시고속국도", "max_spd": "30"}), 0)

    def test_national_roads_and_fast_city_roads_are_class_1(self):
        self.assertEqual(E.road_class({"rd_rank_h": "일반국도", "max_spd": "50"}), 1)
        self.assertEqual(E.road_class({"rd_rank_h": "특별·광역시도", "max_spd": "60"}), 1)

    def test_city_streets_split_at_50(self):
        self.assertEqual(E.road_class({"rd_rank_h": "특별·광역시도", "max_spd": "50"}), 2)
        self.assertEqual(E.road_class({"rd_rank_h": "특별·광역시도", "max_spd": "40"}), 3)

    def test_missing_speed_falls_to_smallest_class(self):
        self.assertEqual(E.road_class({"rd_rank_h": "시·군도", "max_spd": ""}), 3)
        self.assertEqual(E.road_class({}), 3)


class RoadShape(unittest.TestCase):
    """도로중심선 속성 → (폭 m, 차로 수). 자료 값을 그대로 쓰고 지어내지 않는다."""

    def test_width_and_lanes_come_from_the_data(self):
        self.assertEqual(E.road_shape({"rvwd": "20.5", "rdln": "4.000", "onsd": "ITH002"}), (21, 4))
        self.assertEqual(E.road_shape({"rvwd": "1.5", "rdln": "1", "onsd": "ITH002"}), (2, 1))

    def test_one_way_lanes_are_negative(self):
        self.assertEqual(E.road_shape({"rvwd": "8", "rdln": "2", "onsd": E.ONE_WAY}), (8, -2))

    def test_missing_or_bad_width_is_left_out(self):
        self.assertIsNone(E.road_shape({"rvwd": "", "rdln": "2"}))
        self.assertIsNone(E.road_shape({"rvwd": "0", "rdln": "2"}))
        self.assertIsNone(E.road_shape({"rvwd": "넓음", "rdln": "2"}))


class FitBridges(unittest.TestCase):
    """표준노드링크로 고른 다리에 도로중심선 폭을 입힌다. 다리는 x = 0 을 따라 y -60~160 을 건넌다."""
    LINE = LineString([(0, -60), (0, 160)])

    def test_width_comes_from_the_centerline_on_the_bridge_and_that_part_leaves_the_ground_roads(self):
        center = [((30, 6), LineString([(2, -300), (2, 400)]))]
        bridges, flat_roads, lost = E.fit_bridges([(1, self.LINE, 0.0)], center)
        self.assertEqual(lost, 0)
        self.assertEqual([(k, round(extra)) for k, _, extra in bridges], [((30, 6), 0)])
        self.assertAlmostEqual(sum(g.length for _, g in flat_roads), 700 - 220, delta=3)

    def test_riverside_path_under_the_bridge_does_not_shrink_the_width(self):
        center = [((30, 6), LineString([(1, -300), (1, 400)])), ((4, 1), LineString([(-500, 50), (500, 50)]))]
        bridges, _, _ = E.fit_bridges([(1, self.LINE, 0.0)], center)
        self.assertEqual(bridges[0][0], (30, 6))

    def test_two_directions_add_up_lanes_and_keep_the_gap(self):
        center = [((12, 3), LineString([(-9, -300), (-9, 400)])), ((12, 3), LineString([(9, -300), (9, 400)]))]
        bridges, _, _ = E.fit_bridges([(0, self.LINE, 18.0)], center)
        (w, lanes), _, extra = bridges[0]
        self.assertEqual((w, lanes), (12, 6))
        self.assertAlmostEqual(extra, 18, delta=1)

    def test_bridge_without_a_matching_centerline_is_dropped_not_guessed(self):
        bridges, _, lost = E.fit_bridges([(1, self.LINE, 0.0)], [((30, 6), LineString([(200, -300), (200, 400)]))])
        self.assertEqual((bridges, lost), ([], 1))

    def test_rows_carry_width_then_lanes(self):
        self.assertEqual(E.roads_out([((21, -2), LineString([(0, 0), (100, 0)]))]), [[21, -2, 0, 0, 100, 0]])
        self.assertEqual(E.bridges_out([((21, 4), LineString([(0, 0), (0, 100)]), 6.4)]), [[21, 6, 0, 0, 0, 100]])


class RoadNames(unittest.TestCase):
    def link(self, name, lon0, lon1, spd="40"):
        return {"geometry": {"type": "LineString", "coordinates": [[lon0, E.G.CENTER[0]], [lon1, E.G.CENTER[0]]]},
                "properties": {"road_name": name, "max_spd": spd, "rd_rank_h": "특별·광역시도"}}

    def test_links_with_one_name_join_and_take_the_biggest_class(self):
        out = E.road_names_out([self.link("가길", E.G.CENTER[1], E.G.CENTER[1] + 0.001), self.link("가길", E.G.CENTER[1] + 0.001, E.G.CENTER[1] + 0.002, "60")])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0][:2], ["가길", 1])
        self.assertEqual(len(out[0]), 2 + 4)  # 곧은 길이라 두 점만 남는다

    def test_unnamed_and_too_short_roads_are_left_out(self):
        out = E.road_names_out([self.link("", E.G.CENTER[1], E.G.CENTER[1] + 0.002), self.link("-", E.G.CENTER[1], E.G.CENTER[1] + 0.002),
                                self.link("짧은길", E.G.CENTER[1], E.G.CENTER[1] + 0.0002)])
        self.assertEqual(out, [])


class Shapes(unittest.TestCase):
    def test_flat_rounds_to_metres_and_drops_repeated_points(self):
        self.assertEqual(E.flat([(0.2, 0.4), (0.4, 0.1), (10.6, -3.4)]), [0, 0, 11, -3])

    def test_overlapping_polygons_merge_and_small_ones_drop(self):
        a = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
        b = Polygon([(50, 0), (150, 0), (150, 100), (50, 100)])
        tiny = Polygon([(500, 500), (505, 500), (505, 505), (500, 505)])
        out = E.polys_out([a, b, tiny], tol=1.0, min_area=100.0)
        self.assertEqual(len(out), 1)
        xs = out[0][0][::2]
        self.assertEqual((min(xs), max(xs)), (0, 150))

    def test_holes_are_kept_as_extra_rings(self):
        ring = Polygon([(0, 0), (200, 0), (200, 200), (0, 200)], [[(50, 50), (150, 50), (150, 150), (50, 150)]])
        out = E.polys_out([ring], tol=1.0, min_area=100.0)
        self.assertEqual(len(out[0]), 2)


class Bridges(unittest.TestCase):
    """다리 고르기: 강(동서로 흐르는 폭 100m 물 면, y 0~100) 하나를 두고 본다. 좌표는 지도 좌표(m)다."""
    RIVER = Polygon([(-1000, 0), (1000, 0), (1000, 100), (-1000, 100)])
    CITY = {"rd_rank_h": "특별·광역시도", "max_spd": "50"}  # 등급 2
    BRIDGE = {**CITY, "rd_type_h": "교량"}

    def split(self, *items):
        return E.split_bridges(list(items), self.RIVER)

    def length(self, geoms):
        return sum(g.length for _, g in geoms)

    def test_flagged_link_over_water_becomes_a_bridge_as_a_whole(self):
        link = LineString([(0, -60), (0, 160)])  # 둑 위에서 둑 위까지
        bridges, flat_roads = self.split((self.BRIDGE, link))
        self.assertEqual([(k, round(ln.length), extra) for k, ln, extra in bridges], [(2, 220, 0.0)])
        self.assertEqual(flat_roads, [])  # 같은 길을 바닥에 또 그리지 않는다

    def test_flagged_link_on_land_stays_a_flat_road(self):
        link = LineString([(0, -400), (0, -200)])  # 땅 위 고가
        bridges, flat_roads = self.split((self.BRIDGE, link))
        self.assertEqual(bridges, [])
        self.assertEqual(round(self.length(flat_roads)), 200)

    def test_unflagged_road_crossing_water_is_cut_into_bridge_and_flat_parts(self):
        road = LineString([(0, -300), (0, 400)])
        bridges, flat_roads = self.split((self.CITY, road))
        self.assertEqual(len(bridges), 1)
        ys = sorted(y for _, y in bridges[0][1].coords)
        self.assertEqual([round(ys[0]), round(ys[-1])], [-E.BRIDGE_PAD_M, 100 + E.BRIDGE_PAD_M])  # 물가 밖으로 조금 더
        self.assertAlmostEqual(self.length(flat_roads) + bridges[0][1].length, road.length, delta=2.5)  # 나머지는 바닥 도로로 남는다

    def test_road_running_along_the_bank_inside_water_is_not_a_bridge(self):
        riverside = LineString([(-400, 5), (400, 5)])  # 물가에서 5m 안쪽을 800m 따라간다(강변 도로, 복개 하천 위 도로)
        bridges, flat_roads = self.split((self.CITY, riverside))
        self.assertEqual(bridges, [])
        self.assertEqual(round(self.length(flat_roads)), 800)

    def test_short_clip_of_water_is_not_a_bridge(self):
        corner = LineString([(-200, -30), (0, 8), (200, -30)])  # 물 면 모서리를 살짝 스친다
        bridges, _ = self.split((self.CITY, corner))
        self.assertEqual(bridges, [])

    def test_two_directions_become_one_bridge_with_extra_width(self):
        up, down = LineString([(-6, -60), (-6, 160)]), LineString([(6, 160), (6, -60)])  # 12m 떨어진 상행·하행
        bridges, flat_roads = self.split((self.BRIDGE, up), (self.BRIDGE, down))
        self.assertEqual(len(bridges), 1)
        k, ln, extra = bridges[0]
        self.assertAlmostEqual(extra, 12.0, delta=0.5)
        self.assertTrue(all(abs(x) < 0.5 for x, _ in ln.coords))  # 두 선의 가운데
        self.assertEqual(flat_roads, [])

    def test_ramp_beside_a_longer_bridge_is_absorbed(self):
        main = LineString([(0, -60), (0, 400)])
        ramp = LineString([(10, -60), (10, 120)])  # 본선 곁을 따라 강만 건너는 짧은 선
        bridges, _ = self.split((self.BRIDGE, main), (self.BRIDGE, ramp))
        self.assertEqual([round(ln.length) for _, ln, _ in bridges], [460])

    def test_links_left_end_to_end_after_a_ramp_is_absorbed_join_into_one_bridge(self):
        north = LineString([(0, 400), (0, -20)])   # 강을 건너는 본선
        south = LineString([(0, -20), (5, -160)])  # 같은 다리의 남쪽 구간(물가에 살짝 닿는다)
        ramp = LineString([(0, -20), (8, 60), (12, 130)])  # 같은 점에서 갈라져 본선 곁으로 강을 건너는 램프(다리 표시 없음)
        water = Polygon([(-1000, -21), (1000, -21), (1000, 100), (-1000, 100)])
        bridges, _ = E.split_bridges([(self.BRIDGE, north), (self.BRIDGE, south), (self.CITY, ramp)], water)
        self.assertEqual([round(ln.length) for _, ln, _ in bridges], [560])  # 세 선이 만나던 점에서 끊기지 않는다

    def test_far_apart_bridges_stay_separate(self):
        a, b = LineString([(-300, -60), (-300, 160)]), LineString([(300, -60), (300, 160)])
        bridges, _ = self.split((self.BRIDGE, a), (self.BRIDGE, b))
        self.assertEqual(len(bridges), 2)

    def test_without_water_data_every_road_stays_flat(self):
        link = LineString([(0, -60), (0, 160)])
        bridges, flat_roads = E.split_bridges([(self.BRIDGE, link)], None)
        self.assertEqual(bridges, [])
        self.assertEqual(round(self.length(flat_roads)), 220)

    def test_sharp_fold_splits_a_merged_line(self):
        folded = LineString([(0, 0), (0, 200), (10, 60)])  # 올라갔다가 거의 되돌아 내려오는 선
        parts = E.split_at_folds(folded)
        self.assertEqual([round(p.length) for p in parts], [200, 140])
        self.assertEqual(len(E.split_at_folds(LineString([(0, 0), (0, 200), (40, 380)]))), 1)  # 완만한 굽이는 그대로

    def test_output_rows_carry_class_then_extra_width_then_points(self):
        rows = E.bridges_out([(1, LineString([(0.2, -60.4), (0, 160)]), 11.6)])
        self.assertEqual(rows, [[1, 12, 0, -60, 0, 160]])


class BridgeData(unittest.TestCase):
    """만들어 둔 화면 자료(prototype/data/layers.js)의 다리가 약속한 모양인지 본다. 파일이 없으면 건너뛴다."""

    def setUp(self):
        path = ROOT / "prototype" / "data" / "layers.js"
        if not path.exists():
            self.skipTest("layers.js 가 없다")
        text = path.read_text(encoding="utf-8")
        self.data = json.loads(text[text.index("{"):text.rindex("}") + 1])

    def test_bridges_are_inside_the_map_and_long_enough(self):
        bridges = self.data.get("bridges")
        self.assertTrue(bridges, "다리 자료가 없다. scripts/export_layers.py 를 다시 실행한다")
        self.assertEqual(self.data["meta"]["bridges"], len(bridges))
        x0, y0, x1, y1 = E.G.box()
        for b in bridges:
            self.assertTrue(1 <= b[0] <= 100)  # 도로중심선의 폭(m)
            self.assertTrue(0 <= b[1] <= E.BRIDGE_PAIR_M)
            pts = list(zip(b[2::2], b[3::2]))
            self.assertGreaterEqual(len(pts), 2)
            self.assertTrue(all(x0 <= x <= x1 and y0 <= y <= y1 for x, y in pts))
            self.assertGreaterEqual(LineString(pts).length, E.BRIDGE_MIN_M - 2)

    def test_label_says_bridge_shape_is_an_assumption(self):
        self.assertIn("다리", self.data["meta"]["label"])
        self.assertIn("가정", self.data["meta"]["label"])

    def test_roads_carry_real_width_and_lanes_from_the_centerline_data(self):
        roads = self.data["roads"]
        self.assertGreater(len(roads), 5000)
        for w, n, *pts in roads:
            self.assertTrue(1 <= w <= 100 and 1 <= abs(n) <= 16, (w, n))
            self.assertTrue(len(pts) >= 4 and len(pts) % 2 == 0)
        self.assertIn("도로중심선", self.data["meta"]["label"])
        self.assertEqual(self.data["meta"]["bridgesNoWidth"], 0)

    def test_screen_draws_roads_from_the_data_width_not_fixed_class_widths(self):
        html = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("ROAD_STYLE", html)
        self.assertIn("w * k", html)
        note = next(line for line in html.splitlines() if "차로 수만큼" in line and "<br>" in line)
        self.assertIn("다를 수 있", note)


if __name__ == "__main__":
    unittest.main()

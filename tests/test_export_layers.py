"""도로·녹지 화면 자료(prototype/data/layers.js) 만들기 도우미 테스트.

실행: .venv/bin/python -m unittest discover -s tests
원자료(data/raw/layers/)가 없어도 도는 것만 둔다.
"""
import sys
import unittest
from pathlib import Path

from shapely.geometry import Polygon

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


if __name__ == "__main__":
    unittest.main()

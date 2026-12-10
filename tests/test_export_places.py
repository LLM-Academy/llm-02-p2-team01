"""지하철역·지상철·공원·호수 자료(scripts/export_places.py) 만들기."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import export_places as P  # noqa: E402
import geo_local as G  # noqa: E402


def lonlat(x, y):
    lon, lat = G.to_lonlat(x, y)
    return float(lon), float(lat)


def node(x, y, **tags):
    lon, lat = lonlat(x, y)
    return {"type": "node", "lon": lon, "lat": lat, "tags": tags}


def way(pts, **tags):
    geom = [dict(zip(("lon", "lat"), lonlat(x, y))) for x, y in pts]
    lons, lats = [g["lon"] for g in geom], [g["lat"] for g in geom]
    return {"type": "way", "geometry": geom, "tags": tags,
            "bounds": {"minlon": min(lons), "maxlon": max(lons), "minlat": min(lats), "maxlat": max(lats)}}


class Stations(unittest.TestCase):
    def test_name_gets_yeok_once(self):
        self.assertEqual(P.station_name("반고개"), "반고개역")
        self.assertEqual(P.station_name(" 서대구역 "), "서대구역")

    def test_line_from_tags(self):
        self.assertEqual(P.station_line({"station": "monorail"}), 3)
        self.assertEqual(P.station_line({"line": "대구 도시철도 2호선"}), 2)
        self.assertEqual(P.station_line({"train": "yes"}), 0)
        self.assertEqual(P.station_line({"subway": "yes"}), -1)  # 호선을 모르면 가까운 노선으로 정하게 -1

    def test_same_name_nearby_is_one_station_with_both_lines(self):
        out = P.merge_stations([("청라언덕역", 2, 100.0, 100.0), ("청라언덕역", 3, 160.0, 120.0), ("남산역", 3, 900.0, 0.0)])
        self.assertEqual(out, [["청라언덕역", [2, 3], 130, 110], ["남산역", [3], 900, 0]])

    def test_same_name_far_apart_stays_two(self):
        out = P.merge_stations([("용산역", 2, 0.0, 0.0), ("용산역", 2, 3000.0, 0.0)])
        self.assertEqual(len(out), 2)


class Places(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(P.place_of({"natural": "water", "water": "lake", "name": "성당못"}), ("성당못", "water"))
        self.assertEqual(P.place_of({"leisure": "park", "name": "두류공원"}), ("두류공원", "park"))
        self.assertEqual(P.place_of({"tourism": "theme_park", "name": "이월드 E World", "name:ko": "이월드"}), ("이월드", "theme"))

    def test_rivers_and_non_place_names_are_left_out(self):
        self.assertIsNone(P.place_of({"natural": "water", "water": "river", "name": "금호강"}))
        self.assertIsNone(P.place_of({"leisure": "park", "name": "테니스장"}))
        self.assertIsNone(P.place_of({"leisure": "park", "name": "무슨 아파트 (예정)"}))
        self.assertIsNone(P.place_of({"shop": "bakery", "name": "무슨빵집"}))  # 가게 이름은 받지 않는다


class Build(unittest.TestCase):
    def setUp(self):
        self.out = P.build({"fetched": "2026-12-10", "elements": [
            way([(-500, 0), (0, 0), (500, 0)], railway="monorail", name="대구 도시철도 3호선"),
            way([(-500, 300), (500, 300)], railway="subway", name="대구 도시철도 2호선"),
            way([(-500, 600), (500, 600)], railway="rail", name="경부선"),
            way([(-500, 900), (500, 900)], railway="rail", tunnel="yes"),
            node(0, 10, railway="station", name="만평", station="monorail"),
            node(0, 310, railway="station", name="두류", subway="yes"),
            node(G.L, 0, railway="station", name="먼역", station="monorail"),
            way([(1000, 1000), (1200, 1000), (1200, 1200), (1000, 1200), (1000, 1000)], natural="water", water="lake", name="성당못"),
            way([(-1000, -1000), (-900, -1000), (-900, -900), (-1000, -1000)], leisure="park", name="두류공원"),
            way([(G.L, G.L), (G.L + 50, G.L), (G.L + 50, G.L + 50), (G.L, G.L)], leisure="park", name="먼공원"),
        ]})

    def test_only_above_ground_lines_are_drawn(self):
        self.assertEqual(sorted((r["line"], r["up"]) for r in self.out["rails"]), [(0, 0), (3, 1)])

    def test_stations_in_range_with_nearest_line_when_unknown(self):
        self.assertEqual([s[:2] for s in self.out["stations"]], [["두류역", [2]], ["만평역", [3]]])

    def test_places_in_range_and_lake_outline(self):
        self.assertEqual([(p[0], p[1]) for p in self.out["places"]], [("두류공원", "park"), ("성당못", "water")])
        self.assertEqual(len(self.out["lakes"]), 1)
        xs, ys = self.out["lakes"][0][0::2], self.out["lakes"][0][1::2]
        self.assertTrue(all(995 <= x <= 1205 for x in xs) and all(995 <= y <= 1205 for y in ys))

    def test_label_names_the_source(self):
        self.assertIn("OpenStreetMap", self.out["label"])


if __name__ == "__main__":
    unittest.main()

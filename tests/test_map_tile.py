"""지도만 넓힌 칸(다사읍): 자리 잡기, 화면 자료 만들기, 화면 코드의 약속.

이 칸은 지도만 보여 주고 냄새 예측은 계산하지 않는다(2026-12-12 결정). 그래서
  - 칸 자료에는 냄새 단계·농도가 없고, 예보·내 위치·제보는 계산 범위(inDomain) 안에서만 쓴다.
  - 건물 이름(사업장 이름이 섞여 있다)은 화면 자료에 싣지 않는다.
실행: .venv/bin/python -m unittest discover -s tests
"""
import json
import math
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import export_map_tile as T  # noqa: E402
import export_places as P  # noqa: E402
import geo_local as G  # noqa: E402

HTML = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")
DASA_RI = ["달천리", "매곡리", "문산리", "문양리", "박곡리", "방천리", "부곡리", "서재리", "세천리", "이천리", "죽곡리"]


def lonlat(x, y):
    lon, lat = G.to_lonlat(x, y)
    return float(lon), float(lat)


def square(x, y, half, **props):
    """지도 좌표 (x, y) 가운데 한 변 2·half(m) 네모 → 원자료와 같은 경위도 GeoJSON."""
    ring = [lonlat(x + sx * half, y + sy * half) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1))]
    return {"type": "Feature", "properties": props, "geometry": {"type": "Polygon", "coordinates": [ring]}}


def load_tile(name):
    s = (ROOT / "prototype" / "data" / f"tile_{name}.js").read_text(encoding="utf-8")
    head = f"window.SUMGIL_TILES.{name} = "
    return json.loads(s[s.index(head) + len(head):].rstrip().rstrip(";"))


class TilePlace(unittest.TestCase):
    def test_dasa_sits_right_west_of_the_forecast_range(self):
        self.assertEqual(G.MAP_TILES["dasa"], (-G.L, 0.0))
        w, s, e, n = G.tile_box("dasa")
        self.assertEqual((w, s, e, n), (-1.5 * G.L, -G.L / 2, -G.L / 2, G.L / 2))
        self.assertEqual(e, -G.L / 2)  # 계산 범위 서쪽 끝에 빈틈 없이 붙는다

    def test_lonlat_box_covers_the_tile_and_lies_west_of_the_forecast_range(self):
        w, s, e, n = G.tile_bbox_lonlat("dasa", 0)
        for x, y in ((-1.5 * G.L, -G.L / 2), (-G.L / 2, G.L / 2)):
            lon, lat = lonlat(x, y)
            self.assertTrue(w - 1e-6 <= lon <= e + 1e-6 and s - 1e-6 <= lat <= n + 1e-6)
        self.assertLess(e, G.bbox_lonlat(0)[2])
        self.assertLess(w, G.bbox_lonlat(0)[0])


class TileBuildings(unittest.TestCase):
    """건물 높이·종류는 확산 모델(odor_model_v1.real_buildings)과 같은 규칙이고, 이름은 싣지 않는다."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        raw = Path(cls.tmp.name) / "t"
        raw.mkdir()
        cx, cy = G.MAP_TILES["dasa"]
        fc = lambda feats: {"type": "FeatureCollection", "features": feats}  # noqa: E731
        (raw / "damdan.json").write_text(json.dumps(fc([square(cx + 2000, cy, 300, dan_nm="성서산업단지")])))
        (raw / "bldginfo.geojson").write_text(json.dumps(fc([
            square(cx, cy, 10, grnd_flr="0", bld_nm=""),                       # 층수 모름 → 2층으로(가정)
            square(cx + 100, cy, 10, grnd_flr="15", bld_nm="○○아파트 101동"),   # 5층 이상 → 아파트
            square(cx + 2000, cy, 20, grnd_flr="1", bld_nm="○○화학(주)"),      # 산업단지 안 → 공장, 이름은 빠진다
            square(cx - 200, cy, 10, grnd_flr="0", bld_nm="대구지하철2호선 ○○역"),  # 지하 구조물 → 세우지 않는다
            square(cx + 300, cy, 1, grnd_flr="3"),                             # 너무 작다 → 빼기
        ])))
        cls.old, T.RAW = T.RAW, Path(cls.tmp.name)
        import shapely.geometry as sg
        cls.boxes, cls.geoms = T.buildings("t", sg.box(*G.tile_box("dasa")))

    @classmethod
    def tearDownClass(cls):
        T.RAW = cls.old
        cls.tmp.cleanup()

    def test_height_and_kind_follow_the_model_rules(self):
        got = sorted((b[5], b[4]) for b in self.boxes)
        self.assertEqual(got, [("apartment", round(15 * T.FLOOR_M, 1)), ("factory", T.FACTORY_FLOOR_M),
                               ("house", round(T.NO_FLOOR * T.FLOOR_M, 1))])
        self.assertEqual(len(self.geoms), len(self.boxes))

    def test_rows_carry_no_names(self):
        for row in self.boxes:
            self.assertEqual(len(row), 7)
            self.assertEqual([type(v) for v in row if isinstance(v, str)], [str])  # 글자는 종류 하나뿐
            self.assertIn(row[5], {"house", "apartment", "factory"})


class TileAreas(unittest.TestCase):
    def test_ri_boundary_becomes_a_zone_shaped_area(self):
        cx, cy = G.MAP_TILES["dasa"]
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "t").mkdir()
            ft = square(cx, cy, 500, li_cd="2771025621", li_kor_nm="세천리", full_nm="대구광역시 달성군 다사읍 세천리")
            (Path(d) / "t" / "ri.json").write_text(json.dumps({"type": "FeatureCollection", "features": [ft]}))
            old, T.RAW = T.RAW, Path(d)
            try:
                a, = T.areas("t")
            finally:
                T.RAW = old
        self.assertEqual((a["id"], a["name"], a["gu"]), ("2771025621", "세천리", "달성군 다사읍"))
        self.assertEqual(set(a), {"id", "name", "gu", "poly", "holes", "labelAt", "area"})
        self.assertAlmostEqual(a["area"], 1.0, places=1)  # ㎢
        self.assertTrue(abs(a["labelAt"][0] - cx) < 500 and abs(a["labelAt"][1] - cy) < 500)


class TileData(unittest.TestCase):
    """만들어 둔 화면 자료(prototype/data/tile_dasa.js, .bin)가 약속을 지키는지."""

    @classmethod
    def setUpClass(cls):
        cls.t = load_tile("dasa")
        cls.bin = (ROOT / "prototype" / "data" / "tile_dasa.bin").read_bytes()

    def test_same_grid_as_the_forecast_range(self):
        m = self.t["meta"]
        self.assertEqual((m["dx"], m["dy"]), G.MAP_TILES["dasa"])
        self.assertEqual((m["L"], m["n"], m["res"]), (G.L, int(G.L / G.OUT_RES), G.OUT_RES))
        self.assertEqual(len(self.t["terrain"]), m["n"] ** 2)
        self.assertTrue(all(math.isfinite(v) for v in self.t["terrain"]))

    def test_map_only_no_odor_numbers(self):
        self.assertIn("냄새 예측 계산 안 함", self.t["meta"]["label"])
        self.assertIn("가정", self.t["meta"]["label"])
        self.assertEqual(set(self.t), {"meta", "terrain", "water", "areas", "buildings", "roads", "bridges", "roadNames", "parks", "green"})

    def test_eleven_ri_of_dasa(self):
        self.assertEqual([a["name"] for a in self.t["areas"]], DASA_RI)
        self.assertTrue(all(a["gu"] == "달성군 다사읍" and len(a["id"]) == 10 for a in self.t["areas"]))

    def test_buildings_are_inside_the_tile_without_names(self):
        w, s, e, n = G.tile_box("dasa")
        for row in self.t["buildings"]:
            self.assertEqual(len(row), 7)
            self.assertIn(row[5], {"house", "apartment", "factory"})
            self.assertTrue(w <= row[0] <= e and s <= row[1] <= n)

    def test_footprints_match_the_boxes_one_to_one(self):
        self.assertEqual(struct.unpack_from("<I", self.bin, 0)[0], len(self.t["buildings"]))

    def test_rivers_are_there(self):
        self.assertTrue({"금호강", "낙동강"} <= {w["name"] for w in self.t["water"]})


class TilePlaces(unittest.TestCase):
    """역·공원·공공시설도 칸 자리(dx, dy)를 받아 같은 규칙으로 만든다."""

    def test_inside_takes_the_tile_center(self):
        dx, dy = G.MAP_TILES["dasa"]
        self.assertTrue(P.inside(dx, dy, 0, dx, dy))
        self.assertFalse(P.inside(dx, dy))
        self.assertFalse(P.inside(0, 0, 0, dx, dy))

    def test_build_keeps_only_what_is_in_the_tile(self):
        dx, dy = G.MAP_TILES["dasa"]
        el = lambda x, y, **t: {"type": "node", "lon": lonlat(x, y)[0], "lat": lonlat(x, y)[1], "tags": t}  # noqa: E731
        raw = {"fetched": "2026-12-12", "elements": [el(dx, dy + 10, railway="station", name="다사", subway="yes"),
                                                     el(0, 0, railway="station", name="두류", subway="yes")]}
        self.assertEqual([s[0] for s in P.build(raw, dx, dy)["stations"]], ["다사역"])
        self.assertEqual([s[0] for s in P.build(raw)["stations"]], ["두류역"])

    def test_merge_adds_new_ones_once(self):
        out = {"stations": [["두류역", [2], 0, 0]], "places": [["두류공원", "park", 0, 0]], "rails": [1], "lakes": [], "public": [["서구청", "gov", 0, 0]]}
        t = {"stations": [["두류역", [2], -8000, 0], ["다사역", [2], -8000, 0]], "places": [["다사근린공원", "park", -8000, 0]],
             "rails": [2], "lakes": [[0, 0]], "public": [["다사읍행정복지센터", "gov", -8000, 0]]}
        P.merge_tile(out, t)
        self.assertEqual([s[0] for s in out["stations"]], ["다사역", "두류역"])
        self.assertEqual(len(out["places"]), 2)
        self.assertEqual((out["rails"], len(out["lakes"]), len(out["public"])), ([1, 2], 1, 2))

    def test_fetch_date_names_the_tile_when_different(self):
        self.assertEqual(P.with_tile_date("2026-12-11", "dasa", "2026-12-12"), "2026-12-11, 다사읍 쪽 2026-12-12")
        self.assertEqual(P.with_tile_date("2026-12-11", "dasa", "2026-12-11"), "2026-12-11")

    def test_eup_and_myeon_offices_are_offices(self):
        self.assertEqual(P.public_kind("다사읍행정복지센터", "지방행정기관 > 읍행정복지센터")[0], "gov")
        self.assertEqual(P.public_kind("하빈면행정복지센터", "지방행정기관 > 면행정복지센터")[0], "gov")


class TilePage(unittest.TestCase):
    """화면(prototype/index.html)은 칸을 지도로만 쓰고, 예보·내 위치·제보는 계산 범위 안에서만 쓴다."""

    def body(self, name):
        i = HTML.index(f"function {name}(")
        return HTML[i:HTML.index("\nfunction ", i + 1)]

    def test_tile_is_loaded_with_the_shared_cache_tag(self):
        self.assertIn("""document.write('<script src="data/tile_dasa.js' + SUMGIL_V + '"><\\/script>');""", HTML)
        self.assertIn('fetch("data/tile_dasa.bin" + SUMGIL_V)', HTML)

    def test_tile_is_used_only_when_its_grid_matches(self):
        self.assertIn("t.meta.n === NG && t.meta.L === L && t.terrain.length === NG * NG", HTML)

    def test_search_in_the_tile_only_flies_there(self):
        self.assertIn("else if (!inDomain(o.x, o.y)) lookAt(o.x, o.y);", self.body("goFind"))
        look = self.body("lookAt")
        self.assertIn("냄새 예측은 아직 계산하지 않아요", look)
        self.assertNotIn("setMe(", look)
        self.assertNotIn("selectZone(", look)

    def test_ri_are_searchable_but_not_forecast_zones(self):
        self.assertIn('k: "ri"', self.body("buildFindIdx"))
        self.assertNotIn('"ri"', self.body("selectZone"))


if __name__ == "__main__":
    unittest.main()

"""낙동강 물 면: 브이월드 하천 면 대신 OpenStreetMap 물 면을 쓰는지 본다(scripts/river_water.py).

브이월드 하천 면의 낙동강은 강 전체를 한 면으로 거칠게 그려, 계산 범위 안 148ha(꼭짓점 52개)가 실제 강폭을 따라가지 않았다.
OpenStreetMap 물 면은 양쪽 물가를 따라 그려져 있다(계산 범위 안 225ha, 2026-12-16 위성 사진과 비교).
"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

import shapely.geometry as sg
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402
import river_water as R  # noqa: E402

RIVERS = ROOT / "data" / "raw" / "boundary" / "rivers_bbox.json"
DATA = ROOT / "prototype" / "data" / "data.js"
DOM = sg.box(*G.box())


def local(feats, name):
    return unary_union([G.geom_to_local(sg.shape(f["geometry"])).buffer(0) for f in feats if f["properties"]["riv_nm"] == name])


@unittest.skipUnless(R.RAW.exists() and RIVERS.exists(), "낙동강 원자료가 없어 건너뛴다")
class SwapTest(unittest.TestCase):
    def setUp(self):
        self.old = json.loads(RIVERS.read_text(encoding="utf-8"))["features"]
        self.new = R.features(RIVERS)

    def test_raw_is_openstreetmap_nakdong(self):
        """원자료는 Overpass 로 받은 낙동강 요소만 담고, 출처와 받은 날짜가 있다."""
        j = json.loads(R.RAW.read_text(encoding="utf-8"))
        self.assertIn("OpenStreetMap", j["source"])
        self.assertRegex(j["fetched"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertTrue(j["elements"])
        self.assertTrue(all(el["tags"]["name"] == "낙동강" for el in j["elements"]))

    def test_nakdong_inside_domain_follows_the_banks(self):
        """계산 범위 안 낙동강은 OpenStreetMap 물 면이다: 넓이 200~260ha, 꼭짓점 300개 넘게(브이월드는 148ha·52개)."""
        g = local(self.new, "낙동강").intersection(DOM)
        self.assertTrue(200e4 < g.area < 260e4, g.area / 1e4)
        n = sum(len(p.exterior.coords) for p in getattr(g, "geoms", [g]))
        self.assertGreater(n, 300)
        osm = G.geom_to_local(R.nakdong()[0]).intersection(DOM)
        self.assertLess(g.symmetric_difference(osm).area, 1e3)  # 범위 안은 OSM 면 그대로(1,000㎡ 안)

    def test_other_rivers_and_far_nakdong_unchanged(self):
        """다른 하천은 그대로이고(하중도를 뺀 면은 IsletTest 가 본다), 받은 네모 밖 낙동강은 브이월드 면이 남는다."""
        names = lambda fs: sorted(f["properties"]["riv_nm"] for f in fs if f["properties"]["riv_nm"] != "낙동강")
        self.assertEqual(names(self.old), names(self.new))
        isl = R.islets()
        for o in (f for f in self.old if f["properties"]["riv_nm"] != "낙동강"):
            if isl is not None and sg.shape(o["geometry"]).intersects(isl):
                continue
            self.assertIn(o, self.new)
        box = sg.box(*json.loads(R.RAW.read_text(encoding="utf-8"))["bbox_lonlat"])
        far_old = unary_union([sg.shape(f["geometry"]) for f in self.old if f["properties"]["riv_nm"] == "낙동강"]).buffer(0).difference(box)
        far_new = unary_union([sg.shape(f["geometry"]) for f in self.new if f["properties"]["riv_nm"] == "낙동강"]).buffer(0).difference(box)
        self.assertAlmostEqual(far_old.area, far_new.area, delta=far_old.area * 1e-6)

    def test_without_raw_keeps_vworld(self):
        """낙동강 원자료가 없으면 브이월드 하천 면을 그대로 돌려준다."""
        R.nakdong.cache_clear(); R.islets.cache_clear()
        try:
            with mock.patch.object(R, "RAW", ROOT / "data" / "raw" / "osm" / "없는_파일.json"), \
                    mock.patch.object(R, "ISLETS_RAW", ROOT / "data" / "raw" / "osm" / "없는_섬.json"):
                self.assertEqual(R.features(RIVERS), self.old)
        finally:
            R.nakdong.cache_clear(); R.islets.cache_clear()


@unittest.skipUnless(R.ISLETS_RAW.exists() and RIVERS.exists(), "섬 원자료가 없어 건너뛴다")
class IsletTest(unittest.TestCase):
    def test_kumho_islet_is_land(self):
        """금호강 하중도(금호꽃섬, 29ha)는 물 면에서 빠지고, 금호강 물 면은 섬 넓이만큼만 준다."""
        isl = G.geom_to_local(R.islets())
        self.assertTrue(25e4 < isl.area < 33e4, isl.area / 1e4)
        old = local(json.loads(RIVERS.read_text(encoding="utf-8"))["features"], "금호강")
        new = local(R.features(RIVERS), "금호강")
        self.assertGreater(old.intersection(isl).area / isl.area, 0.99)  # 전에는 섬이 통째로 물이었다
        self.assertLess(new.intersection(isl).area, 10.0)
        self.assertAlmostEqual(old.area - new.area, isl.area, delta=isl.area * 0.01)

    def test_map_water_has_no_islet(self):
        """지도 자료(data.js)의 물 면에도 섬이 없다."""
        t = DATA.read_text(encoding="utf-8")
        d = json.loads(t[t.index("{"):t.rindex("}") + 1])
        g = unary_union([sg.Polygon(w["poly"]).buffer(0) for w in d["water"]])
        isl = G.geom_to_local(R.islets())
        self.assertLess(g.intersection(isl).area / isl.area, 0.03)  # 물 면 단순화(8m) 몫만 겹친다


@unittest.skipUnless(R.RAW.exists() and DATA.exists(), "지도 자료가 없어 건너뛴다")
class MapDataTest(unittest.TestCase):
    def test_map_water_uses_openstreetmap_nakdong(self):
        """지도 자료(data.js)의 낙동강 물 면이 OpenStreetMap 물 면과 같은 자리이고, 출처 글에 OpenStreetMap 이 적혀 있다."""
        t = DATA.read_text(encoding="utf-8")
        d = json.loads(t[t.index("{"):t.rindex("}") + 1])
        rings = [w for w in d["water"] if w["name"] == "낙동강"]
        self.assertTrue(rings)
        g = unary_union([sg.Polygon(w["poly"]).buffer(0) for w in rings])
        osm = G.geom_to_local(R.nakdong()[0]).intersection(DOM)
        self.assertLess(g.symmetric_difference(osm).area / osm.area, 0.02)
        self.assertIn("OpenStreetMap", d["meta"]["label"] if isinstance(d["meta"].get("label"), str) else json.dumps(d["meta"], ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()

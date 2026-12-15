"""행정동 경계 만들기(scripts/admdong_zones.py)와 이웃 동 이름표(scripts/export_nearby.py) 테스트.

실행: .venv/bin/python -m unittest discover -s tests
"""
import json
import sys
import unittest
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import MultiPolygon, box
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import admdong_zones as A  # noqa: E402
import export_nearby as NB  # noqa: E402
import geo_local as G  # noqa: E402

DOM = box(*G.box())
HAS_DATA = A.EMD.exists() and A.ADM.exists()


class ZoneIdTest(unittest.TestCase):
    def test_first_8_digits(self):
        self.assertEqual(A.zone_id("2717051000"), "27170510")
        self.assertEqual(A.zone_id("2717066100"), "27170661")  # 평리6동: 앞 7자리까지는 평리5동과 같다

    def test_refuses_codes_that_would_collide(self):
        for bad in ("2717051001", "27170510", "271705100000"):
            with self.assertRaises(ValueError):
                A.zone_id(bad)


class SplitTest(unittest.TestCase):
    def check_fills(self, group, parts):
        self.assertAlmostEqual(unary_union(list(parts.values())).symmetric_difference(group).area, 0, places=6)  # 빈틈도 넘침도 없다
        self.assertAlmostEqual(sum(p.area for p in parts.values()), group.area, places=6)                        # 겹침이 없다

    def test_clips_pieces_to_the_group(self):
        group = box(0, 0, 10, 10)
        parts = A.split(group, {"가": box(-5, -5, 5, 15), "나": box(5, -5, 15, 15)})  # 조각이 바깥으로 삐져나온 경우
        self.check_fills(group, parts)
        self.assertAlmostEqual(parts["가"].area, 50)
        self.assertAlmostEqual(parts["나"].area, 50)

    def test_leftover_goes_to_the_piece_it_touches_most(self):
        group = box(0, 0, 10, 10)
        # 조각 사이 빈틈(x 4~6, 그리고 나 위쪽)은 가 와 10m, 나 와 9m 맞닿는다 → 가 에 붙는다
        parts = A.split(group, {"가": box(-1, -1, 4, 11), "나": box(6, 0, 10, 5)})
        self.check_fills(group, parts)
        self.assertAlmostEqual(parts["나"].area, 20)
        self.assertAlmostEqual(parts["가"].area, 80)

    def test_far_leftover_goes_to_the_nearest_piece(self):
        group = MultiPolygon([box(0, 0, 10, 10), box(20, 0, 22, 2)])
        parts = A.split(group, {"가": box(0, 0, 5, 10), "나": box(5, 0, 10, 10)})  # 떨어진 섬은 어느 조각과도 닿지 않는다
        self.check_fills(group, parts)
        self.assertAlmostEqual(parts["가"].area, 50)
        self.assertAlmostEqual(parts["나"].area, 54)

    def test_drops_zero_area_lines_from_the_pieces(self):
        group = box(0, 0, 10, 10)
        # 가 의 오른쪽 상자는 group 과 변만 맞닿는다 → 자르면 '다각형 + 선' 묶음이 되고, 그 boundary 는 None 이다
        piece = MultiPolygon([box(-5, 0, 5, 10), box(10, 0, 15, 5)])
        self.assertEqual(piece.intersection(group).geom_type, "GeometryCollection")
        parts = A.split(group, {"가": piece, "나": box(5, 0, 9, 10)})  # 자투리(x 9~10)가 있어야 boundary 를 쓴다
        self.check_fills(group, parts)
        for g in parts.values():
            self.assertIn(g.geom_type, ("Polygon", "MultiPolygon"))
        self.assertAlmostEqual(parts["가"].area, 50)
        self.assertAlmostEqual(parts["나"].area, 50)

    def test_areal_keeps_only_pieces_with_area(self):
        from shapely.geometry import GeometryCollection, LineString
        self.assertAlmostEqual(A.areal(GeometryCollection([box(0, 0, 2, 2), LineString([(2, 0), (5, 0)])])).area, 4)
        self.assertTrue(A.areal(GeometryCollection([LineString([(0, 0), (1, 0)])])).is_empty)
        self.assertIsNotNone(A.areal(GeometryCollection()).boundary)


@unittest.skipUnless(HAS_DATA, "경계 원자료 없음(fetch_boundaries.py, fetch_admdong.py)")
class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dongs = A.build(G.geom_to_local)
        cls.emd = {}
        for ft in json.loads(A.EMD.read_text(encoding="utf-8"))["features"]:
            nm = ft["properties"]["full_nm"].split()
            cls.emd[(nm[1], nm[-1])] = G.geom_to_local(shapely.geometry.shape(ft["geometry"])).buffer(0)

    def test_build_survives_last_digit_differences(self):
        """컴퓨터마다 다른 좌표 소수점 끝자리(±1e-12 m)를 흉내 내도 멈추지 않고 넓이가 같다. 고치기 전에는 boundary None 으로 멈췄다."""
        base = {d["name"]: d["geom"].area for d in self.dongs}
        for seed in range(4):
            def noisy(g, seed=seed):
                def f(c):
                    x, y = G.to_local(c[:, 0], c[:, 1])
                    k = np.sin(c[:, 0] * (91813.7 + seed) + c[:, 1] * (57721.3 + 7 * seed))
                    return np.c_[x + k * 1e-12, y + np.cos(k * 1e4 + seed) * 1e-12]
                return shapely.transform(g, f)
            for d in A.build(noisy):
                self.assertIn(d["geom"].geom_type, ("Polygon", "MultiPolygon"), d["name"])
                self.assertAlmostEqual(d["geom"].area, base[d["name"]], delta=1.0, msg=d["name"])  # ㎡

    def test_every_seogu_legal_dong_is_mapped_once(self):
        seen = [(gu, n) for gu, legal, _ in A.DONG_MAP for n in legal]
        self.assertEqual(len(seen), len(set(seen)))
        self.assertEqual({n for gu, n in seen if gu == "서구"}, {n for gu, n in self.emd if gu == "서구"})

    def test_seogu_has_its_17_dongs(self):
        self.assertEqual(sum(d["gu"] == "서구" for d in self.dongs), 17)
        self.assertEqual(len({d["id"] for d in self.dongs}), len(self.dongs))
        self.assertEqual(len({d["name"] for d in self.dongs}), len(self.dongs))

    def test_outer_boundary_is_the_legal_dong_boundary(self):
        """행정동을 모두 합치면 그 법정동들을 합친 것과 같다(구 경계·강가가 지금 지도와 어긋나지 않는다)."""
        for gu, legal, names in A.DONG_MAP:
            group = unary_union([self.emd[(gu, n)] for n in legal])
            made = unary_union([d["geom"] for d in self.dongs if d["gu"] == gu and d["name"] in names])
            self.assertLess(made.symmetric_difference(group).area, 1.0, names)

    def test_dongs_do_not_overlap(self):
        for i, a in enumerate(self.dongs):
            self.assertGreater(a["geom"].area, 0.1e6, a["name"])  # 조각이 통째로 사라지지 않았다
            for b in self.dongs[:i]:
                self.assertLess(a["geom"].intersection(b["geom"]).area, 1.0, (a["name"], b["name"]))

    def test_forecast_keeps_dongs_mostly_inside_the_range(self):
        zones = A.forecast(G.geom_to_local, DOM, G.ZONE_MIN_COVER)
        self.assertEqual(sum(z["gu"] == "서구" for z in zones), 17)
        self.assertEqual({z["name"] for z in zones if z["gu"] == "북구"}, {"고성동", "침산1동", "침산3동", "관문동", "노원동"})
        self.assertTrue(all(z["cover"] >= G.ZONE_MIN_COVER for z in zones))
        out = [d for d in self.dongs if d["id"] not in {z["id"] for z in zones}]
        self.assertEqual([d["name"] for d in out], ["침산2동"])  # 계산 범위에 거의 들지 않는다
        self.assertLess(out[0]["geom"].intersection(DOM).area / out[0]["geom"].area, 0.05)


class RunsTest(unittest.TestCase):
    def test_packs_consecutive_cells(self):
        self.assertEqual(NB.runs(np.array([3, 4, 5, 9, 11, 12])), [3, 3, 9, 1, 11, 2])
        self.assertEqual(NB.runs(np.array([], dtype=int)), [])


@unittest.skipUnless(HAS_DATA, "경계 원자료 없음(fetch_boundaries.py, fetch_admdong.py)")
class NearbyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = NB.build()
        cls.zones = A.forecast(G.geom_to_local, DOM, G.ZONE_MIN_COVER)

    def cells(self, d):
        r = d["cells"]
        return np.concatenate([np.arange(r[i], r[i] + r[i + 1]) for i in range(0, len(r), 2)]) if r else np.array([], dtype=int)

    def test_neighbours_are_not_forecast_dongs(self):
        ids = [d["id"] for d in self.data["dongs"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(ids) & {z["id"] for z in self.zones})
        self.assertFalse({(d["gu"], d["name"]) for d in self.data["dongs"]} & {(z["gu"], z["name"]) for z in self.zones})
        # 다사읍은 읍 이름표 대신 법정리 이름표로 보여 준다. 읍(split)은 이름표 없이 남아 서버가 읍 단위로 예보하고, 리를 누르면 그 읍을 연다
        dasa = [d for d in self.data["dongs"] if d["name"] == "다사읍"]
        self.assertEqual(len(dasa), 1)
        self.assertTrue(dasa[0]["split"] and dasa[0]["cells"])
        ri = [d for d in self.data["dongs"] if d.get("ri")]
        self.assertTrue(ri, "다사읍 리 이름표가 없다(data/raw/map_tiles/dasa/ri.json)")
        self.assertTrue(all(d["gu"] == "달성군 다사읍" and d["name"].endswith("리") and d["cells"] for d in ri))
        self.assertTrue(all(d["up"] == dasa[0]["id"] for d in ri))

    def test_server_marks_only_dongs_in_the_db_zone_table(self):
        """서버 예보 모델에는 DB 동 표(zones)에 있는 이웃 동만 들어간다(add_nearby). 표에 없는 동이 들어가면
        예보 표(forecasts.zone_id → zones.id)에 한꺼번에 넣다가 예보 새로 고침 전체가 실패한다."""
        db = NB.db_zone_ids()
        self.assertTrue({"27710256", "27290515", "27110575"} <= db)  # 다사읍 · 성당동 · 성내2동(20261213130000_zones_nearby.sql)
        for d in self.data["dongs"]:
            self.assertEqual(d["server"], d["id"] in db, d["name"])
        self.assertFalse(any(d["server"] for d in self.data["dongs"] if d.get("ri")))  # 리는 동 표에 없다

    def test_db_zone_ids_reads_every_insert(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            Path(t, "a.sql").write_text("insert into public.zones (id, name, gu) values\n  ('11', '가동', '서구'),\n  ('22', '나동', '서구');\n"
                                        "insert into public.reports (id) values ('99');\n", encoding="utf-8")
            Path(t, "b.sql").write_text("INSERT INTO public.zones (id, name, gu, service) values ('33', '다동', '중구', false);", encoding="utf-8")
            self.assertEqual(NB.db_zone_ids(Path(t)), {"11", "22", "33"})

    def test_no_cell_belongs_to_two_dongs(self):
        nx, ny = self.data["meta"]["nx"], self.data["meta"]["ny"]
        self.assertEqual((nx, ny), G.size(G.OUT_RES))
        seen = np.zeros(nx * ny, int)
        for d in self.data["dongs"]:
            if not d.get("split"):  # 이름표를 띄우지 않는 읍은 리와 칸이 겹쳐도 된다
                seen[self.cells(d)] += 1
        self.assertLessEqual(seen.max(), 1)
        taken = unary_union([z["geom"] for z in self.zones])
        idx = np.flatnonzero(seen)
        x, y = G.X0 + (idx % nx + 0.5) * G.OUT_RES, G.Y0 + (idx // nx + 0.5) * G.OUT_RES
        self.assertFalse(shapely.contains_xy(taken, x, y).any())  # 이웃 동의 칸은 예보 동 밖이다

    def test_file_on_disk_is_current(self):
        s = (ROOT / "prototype" / "data" / "nearby.js").read_text(encoding="utf-8")
        self.assertEqual(json.loads(s[s.index("{"):s.rindex("}") + 1]), json.loads(json.dumps(self.data)))
        self.assertIn("admdongkor", self.data["meta"]["label"])  # 자료 라이선스(CC BY 4.0)가 요구하는 출처 표기


class ScreenContractTest(unittest.TestCase):
    """화면은 동 하나를 여러 고리(poly · holes · more)로 읽는다. more 를 빼먹으면 관문동의 떨어진 덩어리가 지도에서 사라진다."""

    def test_screens_read_the_extra_pieces(self):
        for rel in ("index.html", "resident.js", "screens/public.html", "screens/public-sim.html"):  # 제보 내역(mine.js)은 동 지도를 그리지 않는다
            self.assertIn("z.more" if rel != "screens/public.html" else "q.more", (ROOT / "prototype" / rel).read_text(encoding="utf-8"), rel)

    def test_map_hit_test_uses_every_ring(self):
        html = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")
        self.assertIn("const zoneRings = z => [z.poly, ...(z.holes || []), ...(z.more || [])];", html)
        self.assertIn("const zoneAt = (x, y) => D.zones.find(z => z.poly && inZone(z, x, y));", html)


if __name__ == "__main__":
    unittest.main()

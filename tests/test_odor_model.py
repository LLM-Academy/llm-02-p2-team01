"""확산 모델 계산 도우미 테스트.

실행: .venv/bin/python -m unittest discover -s tests
(odor_model_v1 을 불러오면 data/ 아래 실제 지리 자료를 읽는다. 자료가 없으면 가상 지리로 동작한다.)
"""
import json
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import geo_local as G  # noqa: E402
import odor_model_v1 as M  # noqa: E402


def unrle(s: str, n: int) -> np.ndarray:
    """화면(index.html)의 풀기 방식과 같은 순서로 되돌린다."""
    out = np.zeros(n, np.uint8)
    p = 0
    for tok in s.split(","):
        k = int(tok[1:], 36)
        out[p:p + k] = int(tok[0])
        p += k
    assert p == n
    return out


class RleTest(unittest.TestCase):
    def test_round_trip(self):
        rng = np.random.default_rng(0)
        lv = np.zeros((40, 40), np.uint8)
        lv[5:20, 3:30] = rng.integers(0, 6, (15, 27))
        self.assertTrue(np.array_equal(unrle(M.rle(lv), lv.size), lv.ravel()))

    def test_long_run_uses_base36(self):
        self.assertEqual(M.rle(np.zeros(100, np.uint8)), "02s")  # 100 = '2s'(36진수)
        self.assertEqual(M.rle(np.array([0, 0, 0, 2], np.uint8)), "03,21")


class NightFactorTest(unittest.TestCase):
    def test_only_industrial_groups_scaled(self):
        f = M.night_factor(0.5)
        for g, v in zip(M.GROUPS, f):
            self.assertEqual(v, 0.5 if g["night"] else 1.0)

    def test_facilities_are_not_night_scaled(self):
        ids = {g["id"]: g["night"] for g in M.GROUPS}
        self.assertFalse(ids["water"])
        self.assertFalse(ids["landfill"])
        self.assertFalse(ids["food"])

    def test_extra_sources_use_known_groups(self):
        import pandas as pd
        ex = pd.read_csv(M.ROOT / "data" / "processed" / "odor_sources_extra.csv")
        self.assertTrue(set(ex["group"]) <= set(M.GI))
        self.assertIn("food", set(ex["group"]))  # 상리 음식물 처리 시설(서구청 인터뷰에서 확인)


class GeoTest(unittest.TestCase):
    def test_browser_affine_close_to_projection(self):
        a = G.affine_for_browser()
        # 1차식은 가운데에서 멀수록 어긋난다. 2026-12-13 넓힌 범위(가운데에서 서쪽 12km)에서 6m 안쪽 — 칸(40m)보다 훨씬 작다
        self.assertLess(a["maxErr"], 6.0)
        lat, lon = 35.88243, 128.51100     # 방천리 환경자원사업소(범위 서쪽 끝 부근)
        x, y = G.to_local(lon, lat)
        bx = a["ax"] * (lon - a["lon0"]) + a["bx"] * (lat - a["lat0"])
        by = a["ay"] * (lon - a["lon0"]) + a["by"] * (lat - a["lat0"])
        self.assertLess(np.hypot(bx - x, by - y), 5.0)

    def test_range_covers_seogu(self):
        # 서구 경계 상자(브이월드 LT_C_ADSIGG_INFO)의 네 모서리가 계산 범위 안에 있어야 한다
        for lon, lat in [(128.5163, 35.8545), (128.5819, 35.8957), (128.5163, 35.8957), (128.5819, 35.8545)]:
            x, y = G.to_local(lon, lat)
            self.assertTrue(G.inside(float(x), float(y)), (lon, lat))


class SourceWeightTest(unittest.TestCase):
    def test_dye_total_is_one(self):
        if not M.SOURCES or len(M.SOURCES[0]) < 4:
            self.skipTest("배출원 자료 없음")
        dye = sum(s[2] for s in M.SOURCES if M.GROUPS[s[3]]["id"] == "dye")
        if M.PARK is not None:  # 실제 지리일 때만: 공장 155곳을 합쳐 1
            self.assertAlmostEqual(dye, 1.0, places=6)

    def test_simulate_returns_per_group_fields(self):
        H = np.zeros((M.NY, M.NX))
        Z = np.zeros((M.NY, M.NX))
        c = M.simulate(H, Z, 315, 5.0, "day", 0, 0)
        self.assertEqual(c.shape, (len(M.GROUPS), M.ONY, M.ONX))
        self.assertTrue((c >= 0).all())
        self.assertGreater(c.sum(), 0)


class FacilityWeightTest(unittest.TestCase):
    """처리 시설 다섯 곳의 세기는 부지경계선 복합악취 비율을 따른다(2026-12-10 가중치안)."""

    def setUp(self):
        import pandas as pd
        self.ex = pd.read_csv(M.ROOT / "data" / "processed" / "odor_sources_extra.csv")

    def weight(self, part):
        return float(self.ex.loc[self.ex["name"].str.contains(part), "weight"].iloc[0])

    def test_total_is_kept(self):
        self.assertAlmostEqual(float(self.ex["weight"].sum()), M.FACILITY_TOTAL, places=6)

    def test_follows_boundary_odor_ratio(self):
        want = self.ex["boundary_ou"] / self.ex["boundary_ou"].sum() * M.FACILITY_TOTAL
        for name, w, v in zip(self.ex["name"], self.ex["weight"], want):
            self.assertAlmostEqual(float(w), float(v), delta=0.006, msg=name)  # 소수 둘째 자리로 적어 생기는 차이까지만

    def test_wastewater_is_stronger_than_sewage(self):
        # 경계 측정값: 음식물·분뇨 16.1배 > 공동폐수 13.2배 > 매립장 5.4배 > 달서천 하수 4.3배 > 북부 하수 3.5배
        order = [self.weight(k) for k in ("상리", "공동폐수", "매립장", "달서천", "북부")]
        self.assertEqual(order, sorted(order, reverse=True))
        self.assertEqual(len(set(order)), len(order))

    def test_every_weight_has_basis(self):
        self.assertTrue(self.ex["weight_basis"].astype(str).str.len().gt(5).all())


class IndustryWeightTest(unittest.TestCase):
    def test_other_complexes_are_far_weaker_than_dye_complex(self):
        # 서대구산단 0.08(범위 0.02~0.13), 제3산단은 측정값이 없어 같은 값
        self.assertEqual(set(M.INDUSTRY_WEIGHT), {"서대구", "대구3"})
        self.assertEqual(len(set(M.INDUSTRY_WEIGHT.values())), 1)
        for w in M.INDUSTRY_WEIGHT.values():
            self.assertGreaterEqual(w, 0.02)
            self.assertLessEqual(w, 0.13)

    def test_group_totals(self):
        if M.PARK is None:
            self.skipTest("실제 지리 자료 없음")
        total = {g["id"]: sum(s[2] for s in M.SOURCES if s[3] == i) for i, g in enumerate(M.GROUPS)}
        want = {"dye": 1.0, "water": 0.37, "landfill": 0.10, "food": 0.28, "industry": 0.16}
        for gid, v in want.items():
            self.assertAlmostEqual(total[gid], v, places=6, msg=gid)


class IndustryPointTest(unittest.TestCase):
    """서대구산단 세기를 섬유 염색·가공 사업장 자리에만 두는지 본다(scripts/build_industry_points.py)."""

    def setUp(self):
        if M.PARK is None or not M.INDUSTRY_POINTS.exists():
            self.skipTest("실제 지리 자료나 업체 위치 파일 없음")
        import pandas as pd
        self.pts = pd.read_csv(M.INDUSTRY_POINTS)

    def test_file_has_no_business_names(self):
        # 주민 화면 자료에 사업장 이름이 섞이지 않도록 파일에도 이름·주소를 두지 않는다
        self.assertEqual(set(self.pts.columns),
                         {"park", "industry", "grade", "lat", "lon", "op_hours", "op_days", "source"})

    def test_only_dyeing_firms(self):
        self.assertEqual(len(self.pts[self.pts["park"] == "서대구"]), 19)
        self.assertTrue(self.pts["industry"].str.contains("염색").all())

    def test_seodaegu_weight_sits_on_firm_points(self):
        ps = M.industry_points("서대구")
        want = {(round(float(x), 1), round(float(y), 1)) for x, y in ps}
        got = [s for s in M.SOURCES if s[3] == M.GI["industry"] and (s[0], s[1]) in want]
        self.assertEqual(len(got), 19)
        self.assertAlmostEqual(sum(s[2] for s in got), M.INDUSTRY_WEIGHT["서대구"], places=9)

    def test_third_complex_stays_area_source(self):
        self.assertIsNone(M.industry_points("대구3"))
        n = sum(1 for s in M.SOURCES if s[3] == M.GI["industry"])
        self.assertGreater(n, 19 + 10)  # 제3산단은 150m 간격 점 여러 개로 고르게 퍼진다


class DataJsTest(unittest.TestCase):
    """화면 자료(prototype/data/data.js)가 지금 모델의 세기로 계산한 것인지 본다.
    세기를 바꾸고 모델을 다시 돌리지 않으면 지도와 모델이 어긋나므로 여기서 막는다."""

    def setUp(self):
        if M.PARK is None or not M.OUT.exists():
            self.skipTest("실제 지리 자료나 data.js 없음")
        s = M.OUT.read_text(encoding="utf-8")
        self.data = json.loads(s[s.index("{"):s.rindex("}") + 1])

    def test_group_weights_match_model(self):
        got = {g["id"]: g["weight"] for g in self.data["meta"]["groups"]}
        want = {g["id"]: round(sum(s[2] for s in M.SOURCES if s[3] == i), 3) for i, g in enumerate(M.GROUPS)}
        self.assertEqual(got, want)

    def test_every_facility_has_a_map_symbol(self):
        import pandas as pd
        ex = pd.read_csv(M.ROOT / "data" / "processed" / "odor_sources_extra.csv")
        fac = self.data["facilities"]
        self.assertEqual(len(fac), len(ex))  # 계산에 넣은 시설은 지도 기호도 하나씩 있다
        self.assertEqual(sorted(f["group"] for f in fac), sorted(ex["group"]))


class ZoneTest(unittest.TestCase):
    """동 구역은 행정동이다: 서구 17곳 전체와, 계산 범위에 절반 넘게 든 북구 하단 5곳."""

    def setUp(self):
        if M.PARK is None:
            self.skipTest("실제 지리 자료 없음")

    def test_seogu_first_then_lower_bukgu(self):
        gus = [z["gu"] for z in M.ZONES]
        self.assertEqual(gus.count("서구"), 17)           # 서구 행정동 전체
        self.assertEqual(gus.count("북구"), 5)            # 북구 하단
        self.assertEqual(gus, sorted(gus, key=M.ZONE_GU.index))  # 서구가 먼저
        for gu in M.ZONE_GU:                              # 구 안에서는 행정기관코드 순
            codes = [z["code"] for z in M.ZONES if z["gu"] == gu]
            self.assertEqual(codes, sorted(codes), gu)
        self.assertEqual({z["name"] for z in M.ZONES if z["gu"] == "북구"}, {"고성동", "침산1동", "침산3동", "관문동", "노원동"})

    def test_first_shown_dong_holds_the_dye_complex(self):
        first = next(z for z in M.ZONES if z["id"] == M.DEFAULT_ZONE)
        self.assertEqual(first["name"], "비산7동")        # 염색산단이 든 동
        self.assertEqual(first["gu"], "서구")

    def test_only_dongs_mostly_inside_range(self):
        for z in M.ZONES:
            self.assertGreaterEqual(z["cover"], M.ZONE_MIN_COVER * 100, z["name"])
        names = [z["name"] for z in M.ZONES]
        self.assertEqual(len(names), len(set(names)))    # 화면에서 동 이름만으로 구분되어야 한다
        for far in ("침산2동", "칠성동", "무태조야동", "태전2동"):  # 범위에 조금만 걸친 북구 동은 넣지 않는다
            self.assertNotIn(far, names)

    def test_ids_are_first_8_digits_of_the_office_code(self):
        ids = [z["id"] for z in M.ZONES]
        self.assertEqual(len(ids), len(set(ids)))
        for z in M.ZONES:
            self.assertRegex(z["id"], r"^\d{8}$")         # 서버의 동 번호 규칙(8자리 숫자)
            self.assertEqual(z["code"], z["id"] + "00", z["name"])
            self.assertTrue(z["id"].startswith("27170" if z["gu"] == "서구" else "27230"), z["name"])  # 화면이 앞 5자리로 구를 나눈다
            self.assertTrue(z["legal"], z["name"])        # 이 동에 든 법정동 이름(장소 찾기에서 옛 이름으로 찾는다)

    def test_zones_do_not_overlap_and_stay_in_range(self):
        import shapely
        dom = shapely.box(*M.G.box()).buffer(0.01)
        gs = [M.ZONE_GEOMS[z["id"]] for z in M.ZONES]
        for i, g in enumerate(gs):
            self.assertTrue(dom.contains(g), M.ZONES[i]["name"])
            for j in range(i):
                self.assertLess(g.intersection(gs[j]).area, 1.0, (M.ZONES[i]["name"], M.ZONES[j]["name"]))

    def test_split_dong_keeps_every_big_piece(self):
        """합친 동은 강과 산단에 잘려 여러 덩어리다. 가장 큰 것만 남기면 관문동의 노곡동 쪽(2㎢ 넘음)이 빠진다."""
        z = next(q for q in M.ZONES if q["name"] == "관문동")
        parts = sorted((p.area for p in M.ZONE_GEOMS[z["id"]].geoms), reverse=True)
        self.assertGreaterEqual(len(parts), 2)
        self.assertGreater(parts[1], 2.0e6)
        self.assertGreaterEqual(parts[-1], M.ZONE_MIN_PART)
        self.assertTrue(z["more"])                        # 화면 자료에도 나머지 덩어리가 있다
        gx, gy = np.meshgrid(*M.G.grid(M.OUT_RES))
        mask = M.zone_mask(z, gx, gy)
        self.assertGreater(mask.sum() * M.OUT_RES ** 2, parts[0] * 1.15)  # 동 단계는 모든 덩어리의 칸으로 구한다

    def test_screen_rings_match_the_zone_by_even_odd_rule(self):
        """화면은 poly · holes · more 를 짝홀 규칙으로 읽는다. 그렇게 읽은 모양이 계산에 쓴 구역과 같아야 한다(4m 단순화 오차만)."""
        import shapely
        for z in M.ZONES:
            g = shapely.Polygon()
            for r in [z["poly"], *z["holes"], *z["more"]]:
                g = g.symmetric_difference(shapely.Polygon(r).buffer(0))
            full = M.ZONE_GEOMS[z["id"]]
            self.assertLess(g.symmetric_difference(full).area, 0.03 * full.area, z["name"])
            self.assertTrue(full.buffer(5).contains(shapely.Point(z["labelAt"])), z["name"])  # 이름표는 동 안에 선다

    def test_data_js_has_the_same_zones(self):
        s = (M.ROOT / "prototype" / "data" / "data.js").read_text(encoding="utf-8")
        data = json.loads(s[s.index("{"):s.rindex("}") + 1])
        self.assertEqual([(z["id"], z["name"]) for z in data["zones"]], [(z["id"], z["name"]) for z in M.ZONES])
        self.assertEqual(data["zones"], json.loads(json.dumps(M.ZONES)))
        self.assertEqual(data["meta"]["defaultZone"], M.DEFAULT_ZONE)
        ids = {z["id"] for z in M.ZONES}
        for key in data["frames"]:
            self.assertEqual(set(data["zoneLevels"][key]), ids, key)
            self.assertLessEqual(set(data["zoneSources"][key]), ids, key)  # 냄새가 닿은 동만 들어 있다
        self.assertIn("admdongkor", data["meta"]["label"])  # 자료 라이선스(CC BY 4.0)가 요구하는 출처 표기
        self.assertIn("근사", data["meta"]["label"])


if __name__ == "__main__":
    unittest.main()

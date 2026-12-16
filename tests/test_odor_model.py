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
        if M.PARK is not None:  # 실제 지리일 때만: 배출업소 70곳을 합쳐 1
            self.assertAlmostEqual(dye, 1.0, places=6)

    def test_simulate_returns_per_group_fields(self):
        H = np.zeros((M.NY, M.NX))
        Z = np.zeros((M.NY, M.NX))
        c = M.simulate(H, Z, 315, 5.0, "day", 0, 0)
        self.assertEqual(c.shape, (len(M.GROUPS), M.ONY, M.ONX))
        self.assertTrue((c >= 0).all())
        self.assertGreater(c.sum(), 0)


class WindSpeedTest(unittest.TestCase):
    def test_server_and_model_share_speeds(self):
        from scripts.live_server import DIRS, SPEEDS
        self.assertEqual((DIRS, SPEEDS), (M.DIRS, M.SPEEDS))

    def test_conditions_are_the_ones_screens_use(self):
        c = M.conditions()
        self.assertEqual((len(c), len(set(c))), (64, 64))
        self.assertEqual({(b, t) for *_, b, t in c}, {(1, 1)})


class WindFlowTest(unittest.TestCase):
    """산·건물을 돌아가는 바람과 바람의 흔들림."""

    def test_flow_goes_around_a_blocked_hill(self):
        h = np.ones((40, 60))
        h[15:25, 25:35] = M.LEAK
        (u, v), _ = M.flow_around(h, h, 40.0)
        q = u * h  # 실제로 지나가는 공기의 양
        self.assertLess(q[20, 30], 0.1)          # 산으로는 거의 안 지나가고
        self.assertGreater(q[12, 30], 1.1)       # 옆은 빨라지고
        self.assertGreater(abs(v[14, 24]), 0.1)  # 산 모서리에서 옆으로 꺾인다
        # 산을 둘러싼 상자(행 9~31, 열 19~41)로 들어온 공기만큼 나간다
        n = v * h
        net = q[9:32, 41].sum() - q[9:32, 19].sum() + n[31, 19:42].sum() - n[9, 19:42].sum()
        self.assertLess(abs(net) / q[9:32, 19].sum(), 0.01)

    def test_flat_land_keeps_the_wind_straight(self):
        (u, v), (u2, v2) = M.flow_around(np.ones((20, 30)), np.ones((20, 30)), 40.0)
        np.testing.assert_allclose([u, v2], 1, atol=1e-6)
        np.testing.assert_allclose([v, u2], 0, atol=1e-6)

    def test_only_stable_night_air_is_stopped_by_hills(self):
        self.assertIsNone(M.climb_height(1.0, "day"))
        self.assertIsNone(M.climb_height(5.0, "night"))
        low, mid, high = (M.climb_height(s, "night") for s in (0.5, 1.0, 2.5))
        self.assertTrue(10 < low < mid < high < 120)

    def test_landfill_on_the_hill_is_strongest_at_the_landfill(self):
        """산 위 매립장 냄새는 밤 약한 바람에도 매립장에서 가장 짙고, 멀리 내려가서 더 짙어지지 않는다."""
        from scipy.ndimage import uniform_filter
        g = M.GI["landfill"]
        src = np.array([s[:2] for s in M.SOURCES if s[3] == g])
        if not len(src):
            self.skipTest("매립장 자료가 없다")
        X, Y = np.meshgrid(*M.G.grid(M.OUT_RES))
        far = np.hypot(X - src[:, 0].mean(), Y - src[:, 1].mean())
        H, Z = np.zeros((M.NY, M.NX)), M.terrain()
        for speed in (0.5, 1.0):
            with self.subTest(speed=speed):
                self.assertTrue(M.wind_field(H, Z, 45, speed, "night", 0, 1)[2].any())
                c = uniform_filter(M.simulate(H, Z, 45, speed, "night", 0, 1)[g], 3)
                self.assertGreater(c[far < 500].max(), 1.5 * c[far > 1000].max())

    def test_meander_is_measured_for_every_condition(self):
        for p in M.PERIODS:
            for s in M.SPEEDS:
                self.assertTrue(0.1 < M.MEANDER["sigma_v"][f"{p}_{s}"] < 2)
                self.assertTrue(30 < M.MEANDER["tl"][f"{p}_{s}"] < 1800)

    def test_meander_measure(self):
        from scripts.measure_wind_meander import meander
        steady = meander([270] * 60, [2.0] * 60)
        self.assertAlmostEqual(steady[0], 0, places=6)
        sv, tl = meander([250] * 10 + [290] * 10 + [250] * 10 + [290] * 10 + [250] * 10 + [290] * 10, [2.0] * 60)
        self.assertAlmostEqual(sv, 2 * np.sin(np.radians(20)), places=2)  # 좌우 20도 흔들림
        self.assertTrue(60 < tl < 600)


class FacilityWeightTest(unittest.TestCase):
    """처리 시설 다섯 곳의 세기는 확산 계산 부지경계선 값이 실측 복합악취와 같아지게 정한다(scripts/calibrate_facilities.py)."""

    def setUp(self):
        import pandas as pd
        self.ex = pd.read_csv(M.ROOT / "data" / "processed" / "odor_sources_extra.csv")

    def test_model_boundary_matches_measured(self):
        for name, got, want in zip(self.ex["name"], self.ex["model_boundary_ou"], self.ex["boundary_ou"]):
            self.assertAlmostEqual(float(got), float(want), delta=0.05 * float(want), msg=name)

    def test_every_weight_has_basis(self):
        self.assertTrue(self.ex["weight_basis"].astype(str).str.len().gt(5).all())
        self.assertTrue((self.ex["weight"] > 0).all())


class FacilityLocationTest(unittest.TestCase):
    """하수·폐수 처리 시설과 매립장 점은 실제 부지 가운데에 둔다.

    전에는 장소 검색 점(북부하수처리장축구장 등)을 그대로 써서 북부 점이 서대구로 위에, 달서천·공동폐수 점이 부지 가장자리에 놓였다
    (부지 가운데에서 243·180·103m, 2026-12-16 고침).
    부지: 브이월드 도시계획시설(LT_C_UPISUQ158)과 연속지적도(비산동 2053-3), data/raw/boundary/1216_sewage_plant_sites.json.
    """

    def test_water_points_inside_plant_sites(self):
        import pandas as pd
        import shapely.geometry as sg
        sites = json.loads((ROOT / "data" / "raw" / "boundary" / "1216_sewage_plant_sites.json").read_text(encoding="utf-8"))
        poly = {f["properties"]["site"]: sg.shape(f["geometry"]) for f in sites["features"]}
        ex = pd.read_csv(ROOT / "data" / "processed" / "odor_sources_extra.csv")
        water = ex[ex["group"] == "water"]
        self.assertEqual(len(water), 3)
        for site, key in (("달서천", "달서천"), ("북부", "북부"), ("공동폐수", "공동폐수")):
            row = water[water["name"].str.contains(key)]
            self.assertEqual(len(row), 1, key)
            pt = sg.Point(float(row["lon"].iloc[0]), float(row["lat"].iloc[0]))
            self.assertTrue(poly[site].contains(pt), f"{key} 점이 처리장 부지 밖에 있어요")
            # 가장자리가 아니라 부지 가운데(무게중심에서 20m 안, 계산 칸 40m의 절반)에 둔다
            x, y = G.to_local(pt.x, pt.y)
            mid = G.geom_to_local(poly[site]).centroid
            self.assertLess(mid.distance(sg.Point(float(x), float(y))), 20, f"{key} 점이 부지 가운데에서 벗어났어요")

    def test_landfill_point_is_on_the_landfill_cells(self):
        """매립장 점은 부지 북쪽 입구(관리동·연못 옆, 장소 검색 '쓰레기' 점)가 아니라 쓰레기를 묻는 남쪽 매립 쪽 가운데에 둔다(809m 옮김, 2026-12-16).

        부지: 브이월드 도시계획시설 '기타 폐기물처리시설'(134ha). 매립 쪽: 그 가운데 관리동·공원을 뺀 남쪽(98ha), data/raw/boundary/1216_landfill_site.json."""
        import pandas as pd
        import shapely.geometry as sg
        site = json.loads((ROOT / "data" / "raw" / "boundary" / "1216_landfill_site.json").read_text(encoding="utf-8"))
        part = {f["properties"]["part"]: sg.shape(f["geometry"]) for f in site["features"]}
        ex = pd.read_csv(ROOT / "data" / "processed" / "odor_sources_extra.csv")
        row = ex[ex["group"] == "landfill"]
        self.assertEqual(len(row), 1)
        pt = sg.Point(float(row["lon"].iloc[0]), float(row["lat"].iloc[0]))
        self.assertTrue(part["매립 쪽"].contains(pt), "매립장 점이 매립 쪽 밖에 있어요")
        x, y = G.to_local(pt.x, pt.y)
        mid = G.geom_to_local(part["매립 쪽"]).centroid
        self.assertLess(mid.distance(sg.Point(float(x), float(y))), 20, "매립장 점이 매립 쪽 가운데에서 벗어났어요")
        old = sg.Point(*(float(v) for v in G.to_local(128.511, 35.88243)))  # 옛 점(입구 관리동 옆)은 매립 쪽 밖이다
        self.assertFalse(G.geom_to_local(part["매립 쪽"]).contains(old))


class IndustryWeightTest(unittest.TestCase):
    def test_other_complexes_are_far_weaker_than_dye_complex(self):
        # 서대구산단 0.08은 가정값이다. 주민 지역 조사(이명숙 외 2021)의 세 비율 범위 안에 있어야 한다.
        # 서대구산단 주변(#4·#5 상중이동) ÷ 염색산단 주변(#1·#2 비산동, #3 평리동)
        ratios = {
            "냄새 정도(2015~2018, 바탕 3배 뺌, Table 4)": (3.2 - 3) / (4.5 - 3),  # 0.133
            "감지 비율(2012~2018, Table 3)": 18.1 / 69.4,                        # 0.261
            "최근 감지 비율(2017~2018, 52쪽)": 1.0 / 54.2,                       # 0.018
        }
        self.assertEqual(set(M.INDUSTRY_WEIGHT), {"서대구", "대구3"})
        self.assertEqual(len(set(M.INDUSTRY_WEIGHT.values())), 1)  # 제3산단은 측정값이 없어 같은 값
        for w in M.INDUSTRY_WEIGHT.values():
            self.assertGreaterEqual(w, min(ratios.values()))
            self.assertLessEqual(w, max(ratios.values()))

    def test_group_totals(self):
        if M.PARK is None:
            self.skipTest("실제 지리 자료 없음")
        total = {g["id"]: sum(s[2] for s in M.SOURCES if s[3] == i) for i, g in enumerate(M.GROUPS)}
        import pandas as pd
        ex = pd.read_csv(M.ROOT / "data" / "processed" / "odor_sources_extra.csv")
        want = {"dye": 1.0, "industry": 0.16, **{g: float(ex.loc[ex["group"] == g, "weight"].sum()) for g in ("water", "landfill", "food")}}
        for gid, v in want.items():
            self.assertAlmostEqual(total[gid], v, places=4, msg=gid)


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

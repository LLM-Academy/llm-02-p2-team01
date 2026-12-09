"""확산 모델 계산 도우미 테스트.

실행: .venv/bin/python -m unittest discover -s tests
(odor_model_v1 을 불러오면 data/ 아래 실제 지리 자료를 읽는다. 자료가 없으면 가상 지리로 동작한다.)
"""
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
        self.assertLess(a["maxErr"], 5.0)  # 8km 범위에서 5m 안쪽
        lat, lon = 35.88243, 128.51100     # 방천리 환경자원사업소(범위 서쪽 끝 부근)
        x, y = G.to_local(lon, lat)
        bx = a["ax"] * (lon - a["lon0"]) + a["bx"] * (lat - a["lat0"])
        by = a["ay"] * (lon - a["lon0"]) + a["by"] * (lat - a["lat0"])
        self.assertLess(np.hypot(bx - x, by - y), 5.0)

    def test_range_covers_seogu(self):
        # 서구 경계 상자(브이월드 LT_C_ADSIGG_INFO)의 네 모서리가 계산 범위 안에 있어야 한다
        for lon, lat in [(128.5163, 35.8545), (128.5819, 35.8957), (128.5163, 35.8957), (128.5819, 35.8545)]:
            x, y = G.to_local(lon, lat)
            self.assertLess(max(abs(float(x)), abs(float(y))), G.L / 2)


class SourceWeightTest(unittest.TestCase):
    def test_dye_total_is_one(self):
        if not M.SOURCES or len(M.SOURCES[0]) < 4:
            self.skipTest("배출원 자료 없음")
        dye = sum(s[2] for s in M.SOURCES if M.GROUPS[s[3]]["id"] == "dye")
        if M.PARK is not None:  # 실제 지리일 때만: 공장 155곳을 합쳐 1
            self.assertAlmostEqual(dye, 1.0, places=6)

    def test_simulate_returns_per_group_fields(self):
        H = np.zeros((M.N, M.N))
        Z = np.zeros((M.N, M.N))
        c = M.simulate(H, Z, 315, 5.0, "day", 0, 0)
        self.assertEqual(c.shape, (len(M.GROUPS), M.NO, M.NO))
        self.assertTrue((c >= 0).all())
        self.assertGreater(c.sum(), 0)


class ZoneTest(unittest.TestCase):
    def setUp(self):
        if M.PARK is None:
            self.skipTest("실제 지리 자료 없음")

    def test_seogu_first_then_lower_bukgu(self):
        gus = [z["gu"] for z in M.ZONES]
        self.assertEqual(gus.count("서구"), 9)            # 서구 법정동 전체
        self.assertGreater(gus.count("북구"), 0)          # 북구 하단
        self.assertEqual(set(gus), {"서구", "북구"})
        self.assertEqual(gus, sorted(gus, key=M.ZONE_GU.index))  # 서구가 먼저 → 처음 보이는 동은 서구
        self.assertEqual(M.ZONES[0]["name"], "비산동")

    def test_only_dongs_mostly_inside_range(self):
        for z in M.ZONES:
            self.assertGreaterEqual(z["cover"], M.ZONE_MIN_COVER * 100, z["name"])
        names = [z["name"] for z in M.ZONES]
        self.assertEqual(len(names), len(set(names)))    # 화면에서 동 이름만으로 구분되어야 한다
        for far in ("조야동", "서변동", "태전동"):          # 범위에 조금만 걸친 북구 동은 넣지 않는다
            self.assertNotIn(far, names)


if __name__ == "__main__":
    unittest.main()

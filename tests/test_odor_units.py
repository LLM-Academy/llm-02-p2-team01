"""악취 단위: 서구청 환산식(ppm → OU)과 1~5단계 경계 — backend/odor_units.py"""
import unittest

from backend.odor_units import OU_EDGES, level_of_ou, ou_of, ppm_at


class OdorUnitsTest(unittest.TestCase):
    def test_legal_limits_land_near_20_ou(self):
        """환산식이 맞는지: 지정악취 공업지역 기준(NH₃ 2ppm, H₂S 0.06ppm)이 복합악취 공업지역 기준 20배 가까이 나온다"""
        self.assertAlmostEqual(ou_of("NH₃", 2.0), 18.0, delta=0.5)
        self.assertAlmostEqual(ou_of("H₂S", 0.06), 18.2, delta=0.5)
        self.assertAlmostEqual(ou_of("TVOC", 1.27), 13.1, delta=0.5)

    def test_levels_use_fixed_edges(self):
        self.assertEqual(OU_EDGES, [1.0, 10.0, 15.0, 20.0])
        self.assertEqual([level_of_ou(v) for v in (0.5, 1, 9.9, 10, 15, 19.9, 20, 500)], [1, 2, 2, 3, 4, 4, 5, 5])

    def test_ppm_at_is_inverse(self):
        for item in ("NH₃", "H₂S", "TVOC"):
            self.assertAlmostEqual(ou_of(item, ppm_at(item, 10)), 10, places=6)

    def test_bad_values(self):
        self.assertIsNone(ou_of("NH₃", -1))
        self.assertIsNone(ou_of("온도", 3))


if __name__ == "__main__":
    unittest.main()

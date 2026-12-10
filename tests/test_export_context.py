"""둘레 평면 지도(scripts/export_context.py)의 자리 맞춤과 가장자리 투명도."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import export_context as C  # noqa: E402


class Placement(unittest.TestCase):
    def test_center_and_corners_land_on_the_right_pixels(self):
        n = 1000
        self.assertEqual(tuple(map(float, C.to_px(0, 0, n))), (500.0, 500.0))  # 3D 범위 가운데 = 그림 가운데
        h = C.CONTEXT_L / 2
        self.assertEqual(tuple(map(float, C.to_px(-h, h, n))), (0.0, 0.0))  # 북서쪽 모서리 = 왼쪽 위
        self.assertEqual(tuple(map(float, C.to_px(h, -h, n))), (n, n))

    def test_three_d_square_is_inside_the_solid_part(self):
        # 3D 범위(8km)는 투명해지기 시작하는 곳보다 안쪽이어야 이음매가 보이지 않는다
        self.assertLess(8000 / 2, C.CONTEXT_L / 2 - C.FADE_M)


class Fade(unittest.TestCase):
    def test_edges_are_clear_and_middle_is_solid(self):
        a = C.fade(280)  # 한 점 = 100m
        self.assertLess(a[0, 140], 0.01)
        self.assertLess(a[140, -1], 0.01)
        self.assertEqual(a[140, 140], 1.0)
        self.assertTrue(np.all(np.diff(a[140, :140]) >= 0))  # 가장자리에서 안쪽으로 갈수록 진해진다


if __name__ == "__main__":
    unittest.main()

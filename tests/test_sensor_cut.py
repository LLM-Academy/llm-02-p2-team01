"""냄새 의심 기준값(cut_of): 상위 1%와 평소값 + 최소 오름폭 가운데 큰 값 — scripts/train_forecast_model.py"""
import unittest

from scripts.train_forecast_model import MIN_RISE, cut_of


class CutTest(unittest.TestCase):
    def test_floor_stuck_sensor_needs_real_rise(self):
        # 거의 늘 바닥(0.001)이고 가끔 0.0012 로 흔들리는 센서: 상위 1%만 쓰면 흔들림이 냄새 의심이 된다
        vals = [0.001] * 990 + [0.0012] * 10
        cut = cut_of(vals, "NH₃")
        self.assertAlmostEqual(cut, 0.001 + MIN_RISE["NH₃"])
        self.assertFalse(0.0012 > cut)

    def test_busy_sensor_keeps_top_percent(self):
        # 값이 넓게 퍼진 센서는 상위 1%가 더 커서 그대로 쓴다
        vals = [i / 100 for i in range(1000)]  # 0 ~ 9.99
        self.assertAlmostEqual(cut_of(vals, "TVOC"), 9.8901, places=3)

    def test_unknown_item_uses_top_percent(self):
        self.assertAlmostEqual(cut_of([0.0] * 99 + [1.0], "X"), 0.01, places=6)


if __name__ == "__main__":
    unittest.main()

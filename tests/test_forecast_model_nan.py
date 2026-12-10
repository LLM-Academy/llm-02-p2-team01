import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import forecast


class NanParityTest(unittest.TestCase):
    """서버의 나무 읽기(_leaf)가 빈 값(NaN)을 LightGBM 과 똑같이 다루는지 본다. 센서 없는 동은 센서 입력이 NaN 이다."""

    def test_matches_lightgbm(self):
        try:
            import lightgbm as lgb
            import numpy as np
        except ImportError:
            self.skipTest("lightgbm 이 없는 컴퓨터")
        rng = np.random.default_rng(0)
        X = rng.normal(size=(3000, 4))
        y = (X[:, 0] + np.nan_to_num(X[:, 1]) > 0).astype(int)
        X[rng.random(3000) < 0.3, 1] = np.nan  # 빈 값을 섞어 학습
        m = lgb.LGBMClassifier(n_estimators=30, num_leaves=7, verbose=-1).fit(X, y)
        model = {"trees": m.booster_.dump_model()["tree_info"]}
        T = rng.normal(size=(200, 4))
        T[::3, 1] = np.nan
        T[::5, 0] = 0.0
        want = m.predict_proba(T)[:, 1]
        got = [forecast.predict_prob(model, list(t)) for t in T]
        for a, b in zip(got, want):
            self.assertAlmostEqual(a, b, places=6)

    def test_features_default_nan(self):
        from datetime import datetime
        x = forecast.features(3, 1.0, 2.0, 270, datetime(2026, 12, 1, 12))
        self.assertEqual(len(x), len(forecast.FEATURES))
        self.assertTrue(all(math.isnan(v) for v in x[9:]))
        self.assertEqual(forecast.sky_of_cloud(9), 4.0)


if __name__ == "__main__":
    unittest.main()

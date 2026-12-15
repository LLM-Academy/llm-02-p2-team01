"""예전 예보를 법 기준으로 다시 계산하는 도구(scripts/recalc_forecasts.py) 테스트. DB 는 쓰지 않는다."""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import forecast as F  # noqa: E402
from scripts import recalc_forecasts as R  # noqa: E402

T = datetime(2026, 12, 11, 9, tzinfo=R.KST)


class RecalcTest(unittest.TestCase):
    def test_every_zone_gets_todays_formula_per_issue(self):
        row = lambda issued, h, wd: {"zone_id": "27170103", "issued_at": issued.isoformat(), "target_at": (T + timedelta(hours=h)).isoformat(),  # noqa: E731
                                     "wind_dir": wd, "wind_speed": 2.5, "risk": 5}
        a, b = T, T + timedelta(hours=1)
        new = R.recalc([row(a, 0, 315), row(a, 1, 315), row(b, 1, 90)], {}, F.file_model())
        zones = {z["id"] for z in F.file_model()["zones"]}
        self.assertEqual(len(new), 3 * len(zones))            # 발표마다 따로, 지금 동 전부
        self.assertEqual({r["zone_id"] for r in new}, zones)  # 옛 동 번호로는 저장하지 않는다
        want = {p["zone_id"]: p["base_risk"] for p in F.predict(F.snap([{"tm": b, "wd": 90, "ws": 2.5}]), F.file_model())}
        self.assertEqual({r["zone_id"]: r["risk"] for r in new if r["issued_at"] == b.isoformat()}, want)

    def test_sensor_values_after_the_issue_are_not_used(self):
        seen = {("z", T - timedelta(hours=4)): 1.0, ("z", T - timedelta(hours=1)): 12.0, ("z", T + timedelta(hours=1)): 30.0}
        self.assertEqual(R.sensors_at(seen, T), {"z": (1, T - timedelta(hours=1), [], 12.0)})
        self.assertEqual(R.sensors_at(seen, T - timedelta(hours=9)), {})


if __name__ == "__main__":
    unittest.main()

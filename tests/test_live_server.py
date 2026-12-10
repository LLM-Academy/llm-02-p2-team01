"""바람·예보 연결(scripts/live_server.py)에서 날씨(하늘 상태·강수 형태)를 읽는 부분."""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import live_server as S  # noqa: E402


def item(cat, val, time="1500"):
    return {"category": cat, "fcstDate": "20261209", "fcstTime": time, "fcstValue": str(val)}


class Weather(unittest.TestCase):
    def test_forecast_rows_carry_sky_and_rain_when_present(self):
        rows = S.parse_fcst([item("VEC", 90), item("WSD", 2.1), item("SKY", 4), item("PTY", 1), item("TMP", 8)])
        self.assertEqual((rows[0]["wd"], rows[0]["ws"], rows[0]["sky"], rows[0]["pty"]), (90.0, 2.1, 4, 1))

    def test_wind_only_rows_still_work(self):
        rows = S.parse_fcst([item("VEC", 90), item("WSD", 2.1)])
        self.assertNotIn("sky", rows[0])

    def test_weather_without_wind_is_dropped(self):
        with self.assertRaises(ValueError):
            S.parse_fcst([item("SKY", 3), item("PTY", 0)])

    def test_now_row_borrows_weather_from_the_next_forecast_hour(self):
        now = datetime(2026, 12, 9, 14, 20, tzinfo=S.KST)
        fc = {"base": now - timedelta(hours=1), "rows": [{"tm": now + timedelta(minutes=40), "wd": 90.0, "ws": 2.0, "sky": 3, "pty": 0}]}
        out = S.build(now, {"tm": now - timedelta(minutes=5), "wd": 100.0, "ws": 1.8}, fc)["timeline"]
        self.assertEqual((out[0]["kind"], out[0]["sky"], out[0]["pty"]), ("obs", 3, 0))
        self.assertEqual((out[1]["kind"], out[1]["sky"]), ("fcst", 3))


class Latest(unittest.TestCase):
    def test_obs_and_forecast_are_fetched_at_the_same_time(self):
        import time
        from unittest.mock import patch
        now = datetime(2026, 12, 9, 14, 20, tzinfo=S.KST)

        def slow_obs(_):
            time.sleep(0.4)
            return {"tm": now - timedelta(minutes=5), "wd": 100.0, "ws": 1.8}

        def slow_fcst(_):
            time.sleep(0.4)
            return {"base": now - timedelta(hours=1), "rows": [{"tm": now + timedelta(minutes=40), "wd": 90.0, "ws": 2.0}]}

        S._cache.clear(); S._tried.clear()
        with patch.object(S, "fetch_now", slow_obs), patch.object(S, "fetch_fcst", slow_fcst):
            t = time.monotonic()
            out = S.latest(now)
            took = time.monotonic() - t
        S._cache.clear(); S._tried.clear()
        self.assertLess(took, 0.7)  # 차례로 받으면 0.8초 넘게 걸린다
        self.assertEqual([r["kind"] for r in out["timeline"][:2]], ["obs", "fcst"])


if __name__ == "__main__":
    unittest.main()

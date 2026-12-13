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


class RainAmount(unittest.TestCase):
    """비·눈의 양: 예보 1시간 강수량(PCP)·신적설(SNO)과 관측소 실측 강수량(RN-15m·RN-60m)."""
    AWS = "\n".join([
        "#START7777",
        "# YYMMDDHHMI   STN    WD1    WS1    WDS    WSS   WD10   WS10     TA     RE RN-15m RN-60m RN-12H RN-DAY     HM     PA     PS     TD",
        "202612131855   846   35.2    2.6   19.3    3.0   36.6    2.7    6.8  -99.9    0.5    0.5    1.5    1.5   92.2 1013.4 1022.8    5.6",
        "202612131856   846   32.2    2.6   16.9    2.9   36.2    2.7    6.8  -99.9  -99.9  -99.9    1.5    1.5   92.1 1013.4 1022.8    5.6",
        "#7777END"])

    def test_forecast_amount_words_become_numbers(self):
        cases = {"강수없음": 0, "적설없음": 0, "0": 0, "1mm 미만": 0.5, "1cm 미만": 0.5, "0.5": 0.5, "1.2": 1.2, "3.0mm": 3,
                 "30.0~50.0mm": 40, "50.0mm 이상": 50, "5.0cm 이상": 5}
        for text, want in cases.items():
            self.assertEqual(S.amount(text), want, text)
        self.assertIsNone(S.amount("자료 없음"))

    def test_forecast_rows_carry_rain_and_snow_amount(self):
        rows = S.parse_fcst([item("VEC", 90), item("WSD", 2.1), item("PTY", 1), item("PCP", "1mm 미만"), item("SNO", "적설없음")])
        self.assertEqual((rows[0]["pcp"], rows[0]["sno"]), (0.5, 0))
        rows = S.parse_fcst([item("VEC", 90), item("WSD", 2.1), item("PCP", "알 수 없음")])
        self.assertNotIn("pcp", rows[0])  # 읽을 수 없으면 넣지 않는다(지어내지 않는다)

    def test_observed_rain_is_read_and_missing_values_left_out(self):
        last = S.parse_aws(self.AWS)  # 마지막 줄은 비 값이 비어 있다
        self.assertEqual(last["tm"].minute, 56)
        self.assertNotIn("rn", last)
        first = S.parse_aws(self.AWS.replace(self.AWS.splitlines()[3] + "\n", ""))
        self.assertEqual((first["rn15"], first["rn"]), (0.5, 0.5))

    def test_now_row_uses_observed_rain_not_forecast_amount(self):
        now = datetime(2026, 12, 9, 14, 20, tzinfo=S.KST)
        fc = {"base": now - timedelta(hours=1), "rows": [{"tm": now + timedelta(minutes=40), "wd": 90.0, "ws": 2.0, "sky": 4, "pty": 1, "pcp": 3.0}]}
        out = S.build(now, {"tm": now - timedelta(minutes=5), "wd": 100.0, "ws": 1.8, "rn": 0.5, "rn15": 0.0}, fc)["timeline"]
        self.assertEqual((out[0]["rn"], out[0]["rn15"]), (0.5, 0.0))
        self.assertNotIn("pcp", out[0])
        self.assertEqual(out[1]["pcp"], 3.0)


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
        def slow_past(_):
            time.sleep(0.4)
            return [{"tm": now.replace(minute=0) - timedelta(hours=1), "wd": 270.0, "ws": 1.2}]

        with patch.object(S, "fetch_now", slow_obs), patch.object(S, "fetch_fcst", slow_fcst), patch.object(S, "fetch_past", slow_past):
            t = time.monotonic()
            out = S.latest(now)
            took = time.monotonic() - t
        S._cache.clear(); S._tried.clear()
        self.assertLess(took, 0.7)  # 차례로 받으면 0.8초 넘게 걸린다
        self.assertEqual([r["kind"] for r in out["timeline"][:2]], ["obs", "fcst"])
        self.assertEqual([(r["kind"], r["label"]) for r in out["past"]], [("past", "오늘 13시")])


class Past(unittest.TestCase):
    """지난 시간 바람(종관 시간자료): 화면 막대에서 지금 앞에 보여 준다."""
    TEXT = "\n".join([
        "#START7777",
        "# YYMMDDHHMI STN  WD   WS GST",
        "202612082300 143  29  1.6  -9 -9.0   -9",
        "202612090000 143  25  0.3  -9 -9.0   -9",
        "202612090100 143  -9 -9.0  -9 -9.0   -9",   # 값이 없는 줄
        "202612090200 143  36  2.4  -9 -9.0   -9",
        "202612090300 143   9  5.2  -9 -9.0   -9",
        "#7777END"])

    def test_direction_is_turned_into_degrees_and_empty_rows_dropped(self):
        rows = S.parse_asos(self.TEXT)
        self.assertEqual([(r["tm"].hour, r["wd"], r["ws"]) for r in rows], [(23, 290.0, 1.6), (0, 250.0, 0.3), (2, 0.0, 2.4), (3, 90.0, 5.2)])

    def test_only_hours_before_the_current_hour_oldest_first(self):
        now = datetime(2026, 12, 9, 3, 20, tzinfo=S.KST)
        out = S.past_rows(now, S.parse_asos(self.TEXT))
        self.assertEqual([r["label"] for r in out], ["어제 23시", "오늘 0시", "오늘 2시"])  # 3시(지금 시)는 지금 칸이 맡는다
        self.assertEqual({r["kind"] for r in out}, {"past"})

    def test_calm_hour_keeps_the_direction_before_it(self):
        now = datetime(2026, 12, 9, 3, 20, tzinfo=S.KST)
        out = S.past_rows(now, S.parse_asos(self.TEXT))
        self.assertEqual([(r["dir"], r["speed"]) for r in out], [(270, 1.0), (270, 1.0), (0, 2.5)])  # 0시는 0.3m/s라 23시 풍향을 잇는다

    def test_hours_older_than_the_window_are_left_out(self):
        now = datetime(2026, 12, 9, 12, 5, tzinfo=S.KST)
        self.assertEqual([r["label"] for r in S.past_rows(now, S.parse_asos(self.TEXT))], ["오늘 3시"])

    def test_no_past_data_gives_an_empty_list(self):
        now = datetime(2026, 12, 9, 3, 20, tzinfo=S.KST)
        self.assertEqual(S.build(now, None, None)["past"], [])


if __name__ == "__main__":
    unittest.main()

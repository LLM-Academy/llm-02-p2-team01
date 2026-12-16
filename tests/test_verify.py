import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from backend import server, verify
from backend.odor_units import level_of_ou
from scripts.live_server import KST


def row(risk, observed, hour=12, wind_dir=270, persist=None):
    return {"risk": risk, "observed": observed, "lead_hours": 1, "wind_dir": wind_dir,
            "target_at": datetime(2026, 12, 1, hour, tzinfo=KST), "persist": persist}


class VerifyTest(unittest.TestCase):
    def test_auc(self):
        self.assertEqual(verify.auc([1, 2, 3, 4], [False, False, True, True]), 1.0)
        self.assertEqual(verify.auc([3, 3, 3, 3], [False, True, False, True]), 0.5)  # 같은 점수는 찍기
        self.assertIsNone(verify.auc([1, 2], [True, True]))

    def test_table(self):
        t = verify.table([True, True, False, False], [True, False, True, False])
        self.assertEqual((t["hit_rate"], t["false_alarm"], t["accuracy"]), (0.5, 0.5, 0.5))

    def test_metrics_and_groups(self):
        rows = [row(4, False)] * 30 + [row(1, False, wind_dir=90)] * 20 + [row(4, True, persist=True)] * 10
        m = verify.metrics(rows)
        self.assertEqual((m["n"], m["events"]), (60, 10))
        self.assertGreater(m["groups"]["풍향:서"]["bias"], verify.BIAS)  # 서풍일 때 냄새 예보가 실제보다 많다
        self.assertTrue(verify.claim_ok({"group": "풍향:서", "problem": "over"}, m["groups"]))
        self.assertFalse(verify.claim_ok({"group": "풍향:서", "problem": "under"}, m["groups"]))
        self.assertIsNone(verify.claim_ok({"group": "풍향:북", "problem": "over"}, m["groups"]))  # 자료 없는 조건은 판정 안 함

    def test_grade_rule_and_meta(self):
        few = verify.metrics([row(4, True)] * 5)
        self.assertEqual(verify.grade_rule(few), "판단 보류")
        m = verify.metrics([row(5, True)] * 20 + [row(1, False)] * 40)
        self.assertEqual(verify.grade_rule(m), "좋음")
        meta = verify.meta_check({"grade": "나쁨", "claims": []}, m)
        self.assertFalse(meta["grade_match"])  # AI 등급이 규칙과 다르면 잡아낸다
        self.assertEqual(verify.meta_check(None, m)["agent"], "답 없음")

    def test_zone_observed(self):
        ref = {"nodes": {"7": {"zone_id": "z", "cuts": {"NH₃": 1.0}}}}
        obs = [{"node": "7", "observed_at": "2026-12-01T12:05:00+09:00", "item": "NH₃", "value": 2.0},
               {"node": "7", "observed_at": "2026-12-01T13:00:00+09:00", "item": "NH₃", "value": 0.5}]
        out = verify.zone_observed(obs, ref)  # 서구청 환산식: NH₃ 2ppm ≈ 18 OU(4단계), 0.5ppm ≈ 4 OU(2단계)
        self.assertEqual(level_of_ou(out[("z", datetime(2026, 12, 1, 12, tzinfo=KST))]), 4)
        self.assertEqual(level_of_ou(out[("z", datetime(2026, 12, 1, 13, tzinfo=KST))]), 2)

    def test_level_errors(self):
        e = verify.level_errors([2, 2, 3, 5], [2, 4, 3, 3])
        self.assertEqual((e["mae"], e["exact"], e["within1"]), (1.0, 0.5, 0.5))
        self.assertEqual((e["events"], e["event_mae"], e["event_bias"]), (3, 1.33, 0.0))  # 실제 3단계 이상: -2, 0, +2
        m = verify.metrics([{**row(3, True), "observed_level": 4}, row(2, False)])
        self.assertEqual(m["level_error"]["n"], 1)

    def test_ai_evaluation_once_a_day(self):
        """채점은 매번 하고, 오늘 AI 평가 글이 이미 있으면 AI 는 부르지 않는다."""
        from unittest.mock import MagicMock, patch
        now = datetime(2026, 12, 12, 12, tzinfo=KST)
        db = MagicMock()
        since = db.table().select().eq().not_.is_().gte
        since().limit().execute().data = [{"id": 1}]
        self.assertTrue(verify.evaluated_today(db, now))
        since.assert_called_with("created_at", "2026-12-12T00:00:00+09:00")  # 한국 시간 자정부터
        since().limit().execute().data = []
        self.assertFalse(verify.evaluated_today(db, now))
        with patch.object(verify, "evaluate", return_value=None) as ai:
            r = verify.run([row(3, True)], "live", now, now, ask=False)
            ai.assert_not_called()
            self.assertEqual(r["metrics"]["n"], 1)
            verify.run([row(3, True)], "live", now, now)
            ai.assert_called_once()

    def test_cron_needs_secret(self):
        self.assertEqual(TestClient(server.app).get("/api/cron/verify").status_code, 401)


if __name__ == "__main__":
    unittest.main()


class Rows:
    """Supabase 처럼 range 로 1000줄씩만 주는 가짜 표."""
    def __init__(self, data):
        self.data, self.cut = data, (0, 1000)  # range 없이 부르면 1000줄에서 자른다

    def __getattr__(self, name):
        return lambda *a, **k: self

    def range(self, a, b):
        self.cut = (a, b + 1)
        return self

    def execute(self):
        return type("R", (), {"data": self.data[self.cut[0]:self.cut[1]]})()


class ScoreLiveTest(unittest.TestCase):
    def test_reads_past_1000_rows(self):
        """예보 줄이 1000줄을 넘어도 끝까지 받아 채점한다(전에는 잘려서 새 칸을 못 채웠다)."""
        from datetime import timedelta
        now = datetime(2026, 12, 12, 12, tzinfo=KST)
        ref = {"nodes": {"9": {"zone_id": "z", "cuts": {"NH₃": 1.0}}}}
        hours = [now - timedelta(hours=h) for h in range(2, 30)]
        fc = [{"zone_id": "z", "target_at": t.isoformat(), "issued_at": (t - timedelta(minutes=m)).isoformat(), "risk": 1, "wind_dir": None}
              for t in hours for m in range(50)]  # 1400줄
        obs = [{"node": "9", "observed_at": t.isoformat(), "item": "NH₃", "value": 2.0} for t in hours]
        tables = {"forecasts": fc, "forecast_checks": [], "sensor_obs": obs}
        saved = []

        class Db:
            def table(self, name):
                t = Rows(tables[name])
                t.upsert = lambda rows: saved.extend(rows) or t
                return t
        new = verify.score_live(Db(), now, ref)
        self.assertEqual(len(new), len(fc))
        self.assertTrue(all(r["observed"] for r in new))

    def test_skips_recalculated_rows(self):
        """예보 시각이 지난 뒤 다시 계산한 줄(scripts/backfill_forecasts.py, 발표 시각 > 예보 시각)은 채점하지 않는다."""
        from datetime import timedelta
        now = datetime(2026, 12, 12, 12, tzinfo=KST)
        ref = {"nodes": {"9": {"zone_id": "z", "cuts": {"NH₃": 1.0}}}}
        t = now - timedelta(hours=3)
        fc = [{"zone_id": "z", "target_at": t.isoformat(), "issued_at": (t - timedelta(hours=1)).isoformat(), "risk": 1, "wind_dir": None},
              {"zone_id": "z", "target_at": t.isoformat(), "issued_at": now.isoformat(), "risk": 1, "wind_dir": None}]
        tables = {"forecasts": fc, "forecast_checks": [], "sensor_obs": [{"node": "9", "observed_at": t.isoformat(), "item": "NH₃", "value": 2.0}]}

        class Db:
            def table(self, name):
                r = Rows(tables[name])
                r.upsert = lambda rows: r
                return r
        new = verify.score_live(Db(), now, ref)
        self.assertEqual([r["issued_at"] for r in new], [fc[0]["issued_at"]])

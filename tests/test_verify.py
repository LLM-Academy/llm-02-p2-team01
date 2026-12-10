import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from backend import server, verify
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
        out = verify.zone_observed(obs, ref)
        self.assertTrue(out[("z", datetime(2026, 12, 1, 12, tzinfo=KST))])
        self.assertFalse(out[("z", datetime(2026, 12, 1, 13, tzinfo=KST))])

    def test_cron_needs_secret(self):
        self.assertEqual(TestClient(server.app).get("/api/cron/verify").status_code, 401)


if __name__ == "__main__":
    unittest.main()

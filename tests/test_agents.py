import json
import os
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import requests
from fastapi.testclient import TestClient

from backend import coach, forecast, llm, report, server


class ForecastModelTest(unittest.TestCase):
    def test_tree_walk_matches_lightgbm(self):
        """서버는 lightgbm 없이 나무를 따라간다. lightgbm 이 낸 확률과 같아야 한다."""
        try:
            import lightgbm as lgb
            import numpy as np
        except ImportError:
            self.skipTest("lightgbm 없음(학습용 컴퓨터에서만 시험)")
        rng = np.random.default_rng(0)
        X = rng.normal(size=(400, len(forecast.FEATURES)))
        y = (X[:, 0] + X[:, 2] > 0).astype(int)
        m = lgb.LGBMClassifier(n_estimators=20, num_leaves=7, verbose=-1).fit(X, y)
        model = {"trees": m.booster_.dump_model()["tree_info"]}
        for x in X[:20]:
            self.assertAlmostEqual(forecast.predict_prob(model, list(x)), m.predict_proba([x])[0, 1], places=6)

    def test_level_without_model_uses_diffusion(self):
        self.assertEqual(forecast.level_of(None, 0, []), 1)
        self.assertEqual(forecast.level_of(None, 4, []), 4)

    def test_level_edges(self):
        model = {"edges": [0.1, 0.2, 0.3, 0.4], "trees": []}  # 나무가 없으면 확률 0.5 → 5단계
        self.assertEqual(forecast.level_of(model, 0, [0] * 9), 5)

    def test_model_only_for_sensor_zones(self):
        """센서가 있는 동만 학습 모델 단계, 없는 동은 확산 단계 그대로"""
        model = {"edges": [0.1, 0.2, 0.3, 0.4], "trees": [], "zones": [{"id": "A", "park_km": 0.0}, {"id": "B", "park_km": 1.0}],
                 "zone_levels": {"d0_s1.0_day_b1_t1": {"A": 2, "B": 3}}}
        rows = [{"tm": datetime(2026, 12, 10, 12), "wd": 0, "ws": 1.0, "dir": 0, "speed": 1.0, "period": "day"}]
        with patch.object(forecast, "sensor_zones", return_value=frozenset({"A"})):
            got = {p["zone_id"]: p["base_risk"] for p in forecast.predict(rows, model)}
        self.assertEqual(got, {"A": 5, "B": 3})  # A: 나무가 없으면 확률 0.5 → 5단계, B: 확산 3단계

    def test_ou_model_levels_by_ou_edges(self):
        """OU 를 바로 예측하는 모델: 나무 합 = log10(OU), 확산과 같은 경계(1·10·15·20 OU)로 나눈다"""
        leaf = lambda v: {"tree_structure": {"leaf_value": v}}  # noqa: E731
        model = {"target": "log10_ou", "edges": [1.0, 10.0, 15.0, 20.0], "trees": [leaf(0.5), leaf(0.6)]}  # 10^1.1 ≈ 12.6 OU
        self.assertEqual(forecast.level_of(model, 0, [0] * 15), 3)
        model["trees"] = [leaf(-0.5)]  # 0.3 OU
        self.assertEqual(forecast.level_of(model, 0, [0] * 15), 1)

    def test_model_without_light_wind_falls_back_to_file(self):
        """DB 모델이 새 풍속 칸(0.5m/s) 전에 학습한 것이면 저장소 파일을 쓴다(예보가 KeyError 로 멈추지 않는다)"""
        key = lambda s: forecast.frame_key(forecast.wind.DIRS[0], s, "day")  # noqa: E731
        old, new = {"zone_levels": {key(1.0): {}}}, {"zone_levels": {key(s): {} for s in forecast.wind.SPEEDS}}
        for got, want in ((old, "file"), (new, new)):
            with patch.dict(forecast._model_cache, clear=True), patch.object(forecast, "get_db") as db, \
                    patch.object(forecast, "file_model", return_value="file"):
                db().table().select().order().limit().execute.return_value.data = [{"model": got}]
                self.assertEqual(forecast.load_model(), want)

    def test_carry_downwind_only(self):
        """센서가 냄새를 잡으면(3단계 이상) 바람 아래쪽으로만, 멀어질수록 약하게 잇는다. 고요하거나 2단계면 잇지 않는다"""
        src = [0, 0]
        near, far, up = forecast.carry(5, src, [0, -300], 0, 2.0, False), forecast.carry(5, src, [0, -3000], 0, 2.0, False), \
            forecast.carry(5, src, [0, 300], 0, 2.0, False)  # 북풍: 냄새는 남쪽(y 감소)으로
        self.assertTrue(2 <= near < 5)
        self.assertLess(far, near)
        self.assertEqual(up, 0)
        self.assertEqual(forecast.carry(5, src, [0, -300], 0, 0.2, False), 0)  # 고요
        self.assertGreaterEqual(forecast.carry(5, src, [0, -300], 0, 0.3, False), 2)  # 0.3m/s 부터 흐른다
        self.assertEqual(forecast.carry(2, src, [0, -300], 0, 2.0, False), 0)  # 2단계는 냄새 의심이 아니다

    def test_damp_lowers_downwind_with_sensor(self):
        """센서 동이 확산보다 옅게 재면 그 동을 지나 바람 아래쪽으로 가는 동도 같은 비율로 낮춘다. 배출원보다 줄기 끝이 진해지지 않는다"""
        self.assertEqual(forecast.damp_ratio(2, 40.0), 0.25)  # 2단계 위 경계 10 OU / 확산 최댓값 40 OU
        self.assertEqual(forecast.damp_ratio(5, 40.0), 1.0)
        self.assertEqual(forecast.damp_ratio(3, 5.0), 1.0)  # 확산이 더 옅으면 그대로(올리는 일은 carry)
        model = {"zone_ou": {"k": {"S": [30.0, 40.0], "P": [30.0, 35.0], "Q": [30.0, 35.0]}}, "upwind": {"45": {"P": ["S"]}}}
        hour = lambda: [{"zone_id": "S", "base_risk": 2}, {"zone_id": "P", "base_risk": 5}, {"zone_id": "Q", "base_risk": 5}]  # noqa: E731
        h = hour()
        forecast.damp(h, model, "k", 45, 1.0, frozenset({"S"}))
        self.assertEqual([p["base_risk"] for p in h], [2, 2, 5])  # P: 30 OU × 0.25 = 7.5 OU → 2단계. Q 는 센서 동을 지나지 않는다
        h = hour()
        forecast.damp(h, model, "k", 45, 0.2, frozenset({"S"}))
        self.assertEqual(h[1]["base_risk"], 5)  # 고요하면 흘러가지 않는다

    def test_fallback_uses_sensor_reason(self):
        """센서가 냄새 의심을 잡은 동은 바람이 아니라 센서를 근거로 쓴다"""
        z = {"hours": [{"risk": 4, "dir": 0, "ws": 0.7}], "sensor": {"detected": True, "at": 17, "items": ["TVOC"]}}
        self.assertIn("17시 동네 악취 센서", forecast.fallback(z)["reason"])
        self.assertIn("북풍", forecast.fallback({"hours": z["hours"]})["reason"])

    def test_snap_keeps_direction_when_calm(self):
        rows = forecast.snap([{"tm": datetime(2026, 12, 10, 2), "wd": 90, "ws": 2.0},
                              {"tm": datetime(2026, 12, 10, 3), "wd": 300, "ws": 0.2}])
        self.assertEqual([r["dir"] for r in rows], [90, 90])  # 바람이 거의 없으면 직전 풍향
        self.assertEqual(rows[1]["speed"], 0.5)
        self.assertEqual(rows[0]["period"], "night")


class LlmCheckTest(unittest.TestCase):
    def test_text_ok(self):
        self.assertTrue(llm.text_ok("3시쯤 환기하기 좋아요.", {"3"}))
        self.assertFalse(llm.text_ok("창문", set()))                      # 한 단어만
        self.assertFalse(llm.text_ok("7시에 환기하세요.", {"3"}))          # 입력에 없는 숫자
        self.assertFalse(llm.text_ok("무조건 안전해요.", set()))            # 금지어
        self.assertFalse(llm.text_ok("", set()))
        self.assertFalse(llm.text_ok("외출할 때 마스크를 착용하세요", set()))  # '~해요'체가 아님
        self.assertTrue(llm.text_ok("외출할 때 마스크를 써 주세요.", set()))

    def test_action_matches_level(self):
        self.assertFalse(forecast.action_ok("창문을 닫고 환기해 주세요.", 5, set()))   # 높은 단계에 환기 권유는 어긋남
        self.assertFalse(forecast.action_ok("창문을 닫고 환기하고 외출을 줄여 주세요.", 5, set()))  # 실제로 나온 글
        self.assertTrue(forecast.action_ok("환기는 미루고 창문을 닫아 두는 게 좋아요.", 4, set()))
        self.assertTrue(forecast.action_ok("창문을 닫고 환기는 하지 않는 게 좋아요.", 5, set()))
        self.assertTrue(forecast.action_ok("창문을 닫고 환기 대신 마스크를 써 주세요.", 4, set()))
        self.assertTrue(forecast.action_ok("지금 환기해 주세요.", 2, set()))

    def test_no_key_returns_none(self):
        with patch.dict(os.environ, {"GROQ_API_KEY": ""}):
            self.assertIsNone(llm.ask_json("x", {}, lambda a: True))


class FallbackTest(unittest.TestCase):
    def ask(self, *replies, **kw):
        """replies: 차례로 줄 (상태 코드, 답 글). → (결과, 부른 모델들)"""
        def reply(code, text):
            r = requests.Response()
            r.status_code, r._content = code, json.dumps({"choices": [{"message": {"content": text}}]}).encode()
            return r
        with patch.dict(os.environ, {"GROQ_API_KEY": "k", "GROQ_MODEL": ""}), \
                patch.object(llm.requests, "post", side_effect=[reply(*x) for x in replies]) as post:
            return llm.ask_json("x", {}, lambda a: a["ok"], **kw), [c.kwargs["json"]["model"].split("-")[-1] for c in post.call_args_list]

    def test_limit_moves_to_next_model(self):
        self.assertEqual(self.ask((429, ""), (200, '{"ok":1}')), ({"ok": 1}, ["120b", "27b"]))
        self.assertEqual(self.ask((429, ""), (429, ""), (200, '{"ok":1}')), ({"ok": 1}, ["120b", "27b", "20b"]))
        self.assertEqual(self.ask((429, ""), (429, ""), (429, "")), (None, ["120b", "27b", "20b"]))
        self.assertEqual(self.ask((429, ""), fallback=False), (None, ["120b"]))  # 제보 확인

    def test_other_failures_stay_on_first_model(self):
        self.assertEqual(self.ask((500, ""), (200, '{"ok":0}')), (None, ["120b", "120b"]))


class CoachTest(unittest.TestCase):
    def test_action_table(self):
        self.assertEqual(coach.action_of(5), {"window": "창문 닫기", "outing": "가능하면 더 낮은 시간에", "mask": True})
        self.assertFalse(coach.action_of(3)["mask"])
        self.assertEqual(coach.action_of(1)["window"], "환기하기 좋음")

    def hours(self, *risks):
        t = datetime(2026, 12, 15, 16, tzinfo=coach.KST)
        return [{"at": (t + timedelta(hours=i)).isoformat(), "risk": r, "zone_id": "27170661", "wind_dir": 315, "wind_speed": 1.2} for i, r in enumerate(risks)]

    def facts(self, *risks):
        h = self.hours(*risks)
        return coach.facts("평리6동", h, coach.best_vent(h))

    def test_facts(self):
        f = self.facts(2, 2, 2, 4, 4, 2)
        self.assertEqual([(x["from"], x["level"], x["window"]) for x in f["flow"]],
                         [("지금", 2, "환기하기 좋음"), ("저녁 7시", 4, "창문 닫기"), ("밤 9시", 2, "환기하기 좋음")])
        self.assertEqual((f["dong"], f["best_vent"], f["wind_from"]), ("평리6동", "지금", "북서"))

    def test_message_ok(self):
        f = self.facts(2, 2, 2, 4, 4, 2)
        now = "평리6동은 지금 냄새가 약해서 환기하기 좋아요."
        ok = lambda tip, n=now, g=f: coach.message_ok({"now": n, "tip": tip}, g)  # noqa: E731
        self.assertTrue(ok("저녁 7시부터 짙어질 것으로 예측돼요. 그 전에 창문을 닫아 주세요."))
        self.assertFalse(ok("저녁 6시부터 짙어질 것으로 예측돼요. 그 전에 창문을 닫아 주세요."))  # 없는 시각(동 이름의 6 으로 통과하면 안 된다)
        self.assertFalse(ok("오전 7시부터 짙어질 것으로 예측돼요. 그 전에 창문을 닫아 주세요."))  # 오전·저녁을 바꿔 씀
        self.assertFalse(ok("저녁 7시부터 냄새가 짙어질 것으로 예측돼요."))                      # 창문을 닫으라는 말이 없다
        self.assertFalse(ok("저녁 7시부터 짙어져요. 그 전에 창문을 닫아 주세요."))                # 예측이라고 밝히지 않았다
        flat = self.facts(2, 2, 2)
        self.assertTrue(ok("앞으로도 계속 약할 것으로 예측돼요.", g=flat))
        self.assertFalse(ok("앞으로 더 약해질 것으로 예측돼요.", g=flat))   # 내내 같은데 변한다고 씀
        still = {k: v for k, v in flat.items() if k != "wind_from"}
        self.assertFalse(ok("바람이 약해서 냄새가 적을 것으로 예측돼요.", g=still))  # 받지 않은 바람을 지어냄
        calm, bad = self.facts(2, 3, 2), self.facts(4, 4, 2)
        self.assertFalse(ok("오후 5시에 짙어질 것으로 보여요. 마스크를 써 주세요.", g=calm))        # 3단계인데 마스크
        self.assertFalse(ok("저녁 6시부터 옅어질 것으로 보여요.", "지금 창문을 닫고 환기해 주세요.", bad))  # 짙은데 환기
        self.assertTrue(ok("저녁 6시부터 옅어질 것으로 보여요. 그때 환기해 주세요.", "평리6동은 지금 냄새가 짙어서 창문을 닫아 주세요.", bad))

    def test_message_is_written_once_per_forecast(self):
        """같은 예보 요약이면 저장한 글을 쓰고, 예보가 바뀌면 새로 쓴다. 저장할 칸이 없으면 AI 를 부르지 않는다."""
        h = self.hours(2, 2, 2)
        saved = {}
        db = MagicMock()
        db.table().select().eq().execute.side_effect = lambda: MagicMock(data=[{"coach": saved.get("coach")}])
        db.table().update.side_effect = lambda row: saved.update(json.loads(json.dumps(row))) or MagicMock()
        text = {"now": "지금은 환기하기 좋아요.", "tip": "계속 약할 것으로 예측돼요."}
        with patch.object(coach, "ask_json", return_value=text) as ai:
            first = coach.message(db, "z", "평리6동", h, coach.best_vent(h))
            self.assertEqual(first, {"ai": True, **text})
            self.assertEqual(coach.message(db, "z", "평리6동", h, coach.best_vent(h)), first)
            self.assertEqual(ai.call_count, 1)
            h2 = self.hours(2, 3, 2)
            coach.message(db, "z", "평리6동", h2, coach.best_vent(h2))
            self.assertEqual(ai.call_count, 2)
            ai.return_value = None
            self.assertEqual(coach.message(db, "z", "평리6동", h, coach.best_vent(h)), {"ai": False})
            db.table().select.side_effect = RuntimeError("column does not exist")
            ai.reset_mock()
            self.assertEqual(coach.message(db, "z", "평리6동", h, coach.best_vent(h)), {"ai": False})
            ai.assert_not_called()

    def test_login_required(self):
        self.assertEqual(TestClient(server.app).post("/api/coach", json={}).status_code, 401)


class ReportTest(unittest.TestCase):
    def test_officer_only(self):
        c = TestClient(server.app)
        self.assertEqual(c.post("/api/officer/reports").status_code, 401)
        self.assertEqual(c.get("/api/officer/reports").status_code, 401)

    def test_cron_needs_secret(self):
        with patch.dict(os.environ, {"CRON_SECRET": "s"}):
            c = TestClient(server.app)
            self.assertEqual(c.get("/api/cron/weekly-report").status_code, 401)
            self.assertEqual(c.get("/api/cron/weekly-report", headers={"Authorization": "Bearer x"}).status_code, 401)

    def test_no_llm_means_table_only(self):
        with patch.dict(os.environ, {"GROQ_API_KEY": ""}):
            self.assertIsNone(report.write("current", {"next_24_hours": {}}))


    def test_period_stats(self):
        from scripts.live_server import KST
        fc = [{"zone_id": "a", "target_at": "2026-12-10T19:00:00+09:00", "risk": 4}, {"zone_id": "a", "target_at": "2026-12-10T10:00:00+00:00", "risk": 4},  # 같은 시각
              {"zone_id": "b", "target_at": "2026-12-11T01:00:00+09:00", "risk": 2}]
        reps = [{"zone_id": "a", "smell": "food", "status": "applied"}, {"zone_id": "a", "smell": "food", "status": "pending"}, {"zone_id": "b", "smell": "burnt", "status": "held"}]
        s = report.period_stats(fc, reps, {"a": "비산동", "b": "평리동"}, datetime(2026, 12, 9, tzinfo=KST), datetime(2026, 12, 12, tzinfo=KST))
        self.assertEqual(s["zones"], {"비산동": {"high_hours": 1, "max_risk": 4}, "평리동": {"high_hours": 0, "max_risk": 2}})
        self.assertEqual([(d["date"][-2:], d["max_risk"], d["high_hours"]) for d in s["days"]], [("09", None, 0), ("10", 4, 1), ("11", 2, 0)])
        self.assertEqual(s["clock"][19], 1)
        self.assertEqual(s["reports"]["zones"], {"비산동": {"count": 2, "applied": 1}, "평리동": {"count": 1, "applied": 0}})
        self.assertEqual((s["reports"]["total"], s["reports"]["smells"]["음식물 썩는 냄새"]), (3, 2))

    def test_period_stats_status_and_reason_kinds(self):
        from scripts.live_server import KST
        reps = [{"zone_id": "a", "smell": "food", "status": "filtered", "reason_code": "unrelated"},
                {"zone_id": "a", "smell": "food", "status": "dismissed", "reason_code": "below_need"},
                {"zone_id": "a", "smell": "food", "status": "dismissed", "reason_code": "below_need"},
                {"zone_id": "b", "smell": "burnt", "status": "dismissed", "reason_code": None},  # 이유 종류를 저장하기 전의 제보
                {"zone_id": "b", "smell": "burnt", "status": "applied", "reason_code": None}]
        r = report.period_stats([], reps, {"a": "비산동", "b": "평리동"}, datetime(2026, 12, 9, tzinfo=KST), datetime(2026, 12, 10, tzinfo=KST))["reports"]
        self.assertEqual(r["total"], 5)  # AI가 걸러 낸 제보도 센다
        self.assertEqual(r["status"], {"applied": 1, "dismissed": 3, "filtered": 1, "pending": 0, "held": 0})
        self.assertEqual(r["reasons"], {"dismissed": {"반영 기준에 못 미침": 2, "이유 기록 없음": 1},
                                        "filtered": {"악취와 관계없는 내용": 1}})

    def test_load_period_leaves_out_only_canceled(self):
        from scripts.live_server import KST
        db, q = MagicMock(), MagicMock()
        db.table.return_value = q
        for m in ("select", "gte", "lt", "order", "eq", "neq", "not_", "in_", "range"):
            getattr(q, m).return_value = q
        q.execute.return_value.data = []
        report.load_period(db, {}, datetime(2026, 12, 9, tzinfo=KST), datetime(2026, 12, 10, tzinfo=KST))
        q.neq.assert_called_with("status", "canceled")
        q.in_.assert_not_called()  # 걸러 낸 제보를 빼던 조건은 없다
        self.assertIn("reason_code", q.select.call_args_list[-1].args[0])

    def test_link_rows_pairs(self):
        p = {"zones": {"중리동": {"high_hours": 8, "max_risk": 5}, "평리동": {"high_hours": 3, "max_risk": 4},
                       "팔달동": {"high_hours": 0, "max_risk": 3}, "내당동": {"high_hours": 0, "max_risk": 2}, "원대동": {"high_hours": 0, "max_risk": 1}},
             "reports": {"zones": {"평리동": {"count": 3, "applied": 1}, "내당동": {"count": 1, "applied": 0}}}}
        rows = report.link_rows(p, {"중리동": {"max_risk": 4, "high_hours": 5}, "팔달동": {"max_risk": 3, "high_hours": 0}})
        self.assertEqual(rows["중리동"]["짝"], [report.PAIR["high_ahead"], report.PAIR["some_no_report"]])
        self.assertEqual(rows["평리동"]["짝"], [report.PAIR["high_report"]])
        self.assertEqual(rows["팔달동"]["짝"], [report.PAIR["some_no_report"]])
        self.assertEqual(rows["내당동"]["짝"], [report.PAIR["report_low"]])
        self.assertFalse(any("+" in v for v in report.PAIR.values()))  # 기호 없이 문장 조각으로
        self.assertNotIn("원대동", rows)  # 이을 사실이 없는 동은 뺀다
        self.assertEqual(rows["팔달동"]["앞으로 24시간 최고 예측 단계"], 3)
        week = report.link_rows(p, prev={"zones": {"중리동": {"high_hours": 2, "max_risk": 4}}})
        self.assertIn("지난주보다 4단계 이상 예측이 길어짐", week["중리동"]["짝"])
        self.assertNotIn("앞으로 24시간 최고 예측 단계", week["중리동"])

    def test_write_links_without_numbers(self):
        p = {"zones": {"평리1동": {"high_hours": 3, "max_risk": 4}}, "reports": {"zones": {"평리1동": {"count": 2, "applied": 0}}}}
        stats = {"period": p, "next_24_hours": {}}
        good = ["평리1동은 기간 중 높은 단계가 예측되었고 접수된 제보도 있어, 예측과 주민 제보가 같은 방향을 가리킵니다.",
                "평리1동은 앞으로 하루는 낮은 단계가 예측되어, 예측 추이를 이어서 확인할 필요가 있습니다."]
        seen = []
        with patch.object(report, "ask_json", side_effect=lambda t, d, check, style: seen.append((d, check)) or {"links": good}):
            self.assertEqual(report.write("current", stats), {"links": good})
        data, check = seen[0]
        self.assertIn("평리1동", data["동별 연결표(대상 기간)"])
        self.assertTrue(check({"links": good}))  # 동 이름 속 숫자는 된다
        self.assertFalse(check({"links": [good[0], "평리1동은 4단계 이상이 3시간 예측되었습니다."]}))  # 숫자는 다시 쓰게 한다
        self.assertFalse(check({"links": [good[0]]}))  # 2~3문장
        self.assertFalse(check({"links": [good[0], "평리1동은 확인이 필요해요."]}))  # 보고서 문체
        self.assertFalse(check({"links": [good[0], "기간 예측이 높음과 제보 있음이 연결되어 있어 현황 파악이 필요합니다."]}))  # 표 말투, 동 이름 없음
        self.assertTrue(check({"links": [good[0], "대상 기간에 평리1동은 예측 단계가 높으며 접수된 제보가 있어 현황 파악이 필요합니다."]}))
        with patch.object(report, "ask_json") as ask:
            self.assertIsNone(report.write("current", {"period": {"zones": {}, "reports": {"zones": {}}}}))
            ask.assert_not_called()  # 이을 사실이 없으면 부르지 않는다

    def test_pages_reads_past_1000_rows(self):
        class Q:
            def range(self, a, b): self.ab = a, b; return self
            def execute(self): return type("R", (), {"data": list(range(2500))[self.ab[0]:self.ab[1] + 1]})
        self.assertEqual(len(report.pages(Q())), 2500)

    def test_range_is_checked(self):
        from datetime import timedelta
        from scripts.live_server import KST
        today = datetime.now(KST).date()
        c = TestClient(server.app)
        day = lambda n: (today + timedelta(days=n)).isoformat()
        for start, end in ((0, -1), (-31, 0), (0, 1)):  # 거꾸로, 32일, 내일
            self.assertEqual(c.post("/api/officer/reports", json={"start": day(start), "end": day(end)}).status_code, 422)
        self.assertEqual(c.post("/api/officer/reports", json={"start": day(0), "end": day(0), "image": "data:text/html,x"}).status_code, 422)
        self.assertEqual(c.post("/api/officer/reports", json={"start": day(-30), "end": day(0)}).status_code, 401)  # 기간은 맞고 로그인만 없다

    def test_report_tone(self):
        self.assertTrue(report.formal("비산동에서 4단계 이상이 예측되었습니다."))
        self.assertTrue(report.formal("창문 관리 안내 필요"))
        self.assertFalse(report.formal("냄새가 짙을 것으로 보여요."))


class DailyTest(unittest.TestCase):
    def test_top_of_each_day(self):
        """일별 예보: 하루 중 가장 높은 단계. 이미 낸 예보가 있는 시각은 그 값을 쓰고, 자료가 없는 날은 비운다."""
        from scripts.live_server import KST
        at = lambda d, h: datetime(2026, 12, d, h, tzinfo=KST)
        preds = [{"target_at": at(11, 9), "base_risk": 5}, {"target_at": at(11, 22), "base_risk": 2},
                 {"target_at": at(12, 3), "base_risk": 3}, {"target_at": at(12, 6), "base_risk": 3}]
        stored = [{"target_at": "2026-12-11T00:00:00+00:00", "risk": 1},   # 한국 시간 11일 9시
                  {"target_at": "2026-12-10T15:30:00+00:00", "risk": 1}]   # 한국 시간으로는 11일 0시 30분
        days = forecast.daily_tops(preds, stored, at(11, 10))
        self.assertEqual([d["offset"] for d in days], [-3, -2, -1, 0, 1, 2, 3])
        self.assertEqual((days[3]["date"], days[3]["risk"], days[3]["hour"]), ("2026-12-11", 2, 22))
        self.assertEqual((days[4]["risk"], days[4]["hour"]), (3, 3))
        self.assertIsNone(days[2]["risk"])


class ByAgentTest(unittest.TestCase):
    def test_fixed_sentence_is_not_agent(self):
        """마스코트는 에이전트가 쓴 설명을 먼저 말한다: 정해진 문장은 에이전트 글로 치지 않는다."""
        from backend import forecast
        fixed = forecast.fallback({"hours": [{"risk": 1, "dir": 315, "ws": 0.7}]})
        self.assertFalse(forecast.by_agent(fixed))
        self.assertFalse(forecast.by_agent(None))
        self.assertTrue(forecast.by_agent({"reason": "염색산단 쪽에서 바람이 불어올 것으로 보여요.", "action": ""}))


if __name__ == "__main__":
    unittest.main()

import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from backend import odor_reports as rep, server


class FakeDb:
    """조건(eq, in_, not_.in_ 등)을 실제로 거르는 작은 가짜 DB."""
    def __init__(self, **tables): self.tables = tables
    def table(self, name): return FakeQuery(self.tables[name])


class FakeQuery:
    OPS = {"eq": lambda a, b: a == b, "in_": lambda a, b: a in b, "gt": lambda a, b: a > b, "gte": lambda a, b: a >= b,
           "lt": lambda a, b: a < b}

    def __init__(self, rows): self.rows, self.patch, self.neg = rows, None, False

    def __getattr__(self, name):
        if name == "not_":
            self.neg = True
            return self
        if name not in self.OPS:
            return lambda *a, **k: self  # select, order, limit
        neg, self.neg = self.neg, False

        def where(col, val):
            self.rows = [r for r in self.rows if self.OPS[name](r[col], val) != neg]
            return self
        return where

    def update(self, patch):
        self.patch = patch
        return self

    def execute(self):
        for r in self.rows:
            r.update(self.patch or {})
        return type("Res", (), {"data": self.rows})


class CancelTest(unittest.TestCase):
    def setUp(self):
        from datetime import datetime
        from unittest.mock import patch
        now = datetime.now(rep.wind.KST)
        base = {"zone_id": "27170102", "strength": 2, "smell": "burnt", "occurred_at": now.isoformat(), "created_at": now.isoformat()}
        self.now, self.reports = now, [{**base, "id": i, "user_id": u, "status": s} for i, u, s in
            [(1, "a", "pending"), (2, "b", "pending"), (3, "a", "applied"), (4, "a", "dismissed"), (5, "a", "held"), (6, "a", "filtered")]]
        self.db = FakeDb(reports=self.reports, profiles=[{"id": "a", "household_key": "h1"}, {"id": "b", "household_key": "h2"}],
                         latest_forecasts=[])
        for k, v in {"get_db": self.db, "current_user_id": "a", "current_admin_id": "x"}.items():
            p = patch.object(rep, k, return_value=v)
            p.start()
            self.addCleanup(p.stop)
        self.client = TestClient(server.app)
        self.cancel = lambda i: self.client.post(f"/api/me/reports/{i}/cancel")

    def test_only_mine_and_before_reflection(self):
        self.assertEqual(self.cancel(2).status_code, 404)   # 남의 제보
        self.assertEqual(self.cancel(99).status_code, 404)
        for i in (3, 4):  # 반영됨, 반영 안 함
            self.assertEqual(self.cancel(i).status_code, 409)
        self.assertEqual([r["status"] for r in self.reports[1:4]], ["pending", "applied", "dismissed"])
        for i in (1, 5, 6):
            r = self.cancel(i)
            self.assertEqual((r.status_code, r.json()), (200, {"id": i, "status": "canceled"}))
        self.assertEqual(self.cancel(1).status_code, 409)   # 두 번 취소
        self.assertIn("handled_at", self.reports[0])
        self.assertNotIn("handled_by", self.reports[0])

    def test_spots_only_current_applied_and_no_user(self):
        from datetime import timedelta
        at = lambda h: (self.now - timedelta(hours=h)).isoformat()
        for r, lat, h in zip(self.reports, (35.881, 35.882, 35.883, 35.884, 35.885, 35.886), (0, 0, 1, 0, 0, 0)):
            r.update(spot_lat=lat, spot_lon=128.55, handled_at=at(h))
        self.assertEqual(rep.spots(self.db, self.now), {"27170102": [(35.883, 128.55)]})  # 반영된 3번만, 계정 없이 자리만
        self.reports[2]["handled_at"] = at(3)  # 반영 시간(2시간)이 지났다
        self.assertEqual(rep.spots(self.db, self.now), {})

    def test_report_place_is_rounded(self):
        from unittest.mock import MagicMock, patch
        db = MagicMock()
        db.rpc.return_value.execute.return_value.data = {"id": 1, "created_at": "a", "updated_at": "b", "smell": "food",
                                                         "strength": 2, "forecast_risk": 1, "occurred_at": "a"}
        body = {"zone_id": "z", "smell": "food", "strength": 2, "lat": 35.881234, "lon": 128.556789}
        with patch.object(rep, "get_db", return_value=db), patch.object(rep, "window_rows", return_value=[]), \
                patch.object(rep, "auto_handle", return_value={"people": 1, "target": 2, "status": "pending"}):
            self.assertEqual(self.client.post("/api/reports", json=body).status_code, 200)
        db.table.return_value.update.assert_called_once_with({"spot_lat": 35.881, "spot_lon": 128.557})

    def test_my_reports_give_reason_only_when_dismissed(self):
        """반영하지 않은 이유의 종류는 관리자가 거절한 제보에만 준다. AI가 걸러 낸 제보의 이유는 주민에게 보내지 않는다."""
        for r in self.reports:
            r["reason_code"] = "duplicate" if r["status"] in ("dismissed", "filtered") else None
        got = {r["id"]: r["reason_code"] for r in self.client.get("/api/me/reports").json()["reports"]}
        self.assertEqual(got, {1: None, 3: None, 4: "duplicate", 5: None, 6: None})

    def test_canceled_is_not_counted(self):
        self.reports[2]["status"] = "dismissed"  # a 의 제보는 1번만 센다
        self.assertEqual(rep.recent(self.db, self.now)["27170102"]["people"], 2)
        self.cancel(1)
        self.assertEqual(rep.recent(self.db, self.now)["27170102"]["people"], 1)

    def test_canceled_in_admin_all_but_not_open(self):
        self.cancel(1)
        ids = lambda s: [r["id"] for r in self.client.get(f"/api/admin/reports?status={s}").json()["reports"]]
        self.assertNotIn(1, ids("open"))
        self.assertIn(1, ids("all"))
        self.assertEqual(self.client.post("/api/admin/reports/handle", json={"ids": [1], "action": "apply"}).status_code, 409)

    def test_history_leaves_out_canceled(self):
        from datetime import timedelta
        for r in self.reports[:2]:
            r["occurred_at"] = (self.now - timedelta(days=1)).isoformat()
        self.cancel(1)
        self.assertEqual(self.client.get("/api/history?zone=27170102&days=1").json()["days"][0]["total"], 1)

    def test_history_joins_reports_of_merged_old_zones(self):
        from datetime import timedelta
        at = (self.now - timedelta(days=1)).isoformat()
        self.db.tables["reports"] = [{"user_id": u, "zone_id": z, "smell": "burnt", "status": "applied", "occurred_at": at}
                                     for u, z in (("a", "27170107"), ("b", "27170103"))]
        total = lambda z: self.client.get(f"/api/history?zone={z}&days=1").json()["days"][0]["total"]  # noqa: E731
        self.assertEqual((total("27170695"), total("27170620")), (1, 0))  # 원대동1가 → 원대동, 나뉜 평리동은 세지 않는다


class OdorReportsTest(unittest.TestCase):
    def test_people_are_accounts(self):
        reports = [{"user_id": "a", "zone_id": "z1", "strength": 2}, {"user_id": "b", "zone_id": "z1", "strength": 4},
                   {"user_id": "a", "zone_id": "z1", "strength": 3}, {"user_id": "c", "zone_id": "z2", "strength": 2}]
        out = rep.people_by_zone(reports)
        self.assertEqual(out["z1"]["people"], 2)  # 같은 건물 이웃 a, b는 2명, a가 두 번 제보해도 1명
        self.assertEqual(out["z2"]["people"], 1)

    def test_target_is_median_of_strongest_per_person(self):
        reports = [{"user_id": u, "zone_id": "z", "strength": s} for u, s in [("a", 2), ("a", 5), ("b", 3), ("c", 2)]]
        out = rep.people_by_zone(reports)
        self.assertEqual(out["z"], {"people": 3, "target": 3})  # 사람별 5, 3, 2 → 가운데 3 → 예보 3단계

    def test_faint_counted_and_strong_reaches_5(self):
        faint = [{"user_id": "a", "zone_id": "z", "strength": 1}]
        self.assertEqual(rep.people_by_zone(faint)["z"], {"people": 1, "target": 1})  # 거의 없음도 센다: 예보를 1단계로 내린다
        strong = [{"user_id": u, "zone_id": "z", "strength": 5} for u in "abc"] + [{"user_id": "d", "zone_id": "z", "strength": 1}]
        self.assertEqual(rep.people_by_zone(strong)["z"], {"people": 4, "target": 5})

    def test_adjust_up_and_down(self):
        rows = [{"target_at": "t1", "risk": 1}, {"target_at": "t2", "risk": 3}, {"target_at": "t3", "risk": 5}]
        self.assertEqual(rep.adjusted(rows, 3), [{"target_at": "t1", "risk": 3}, {"target_at": "t3", "risk": 3}])

    def test_login_and_input_checked(self):
        client = TestClient(server.app)
        self.assertEqual(client.post("/api/reports", json={"zone_id": "27170102", "smell": "burnt", "strength": 2}).status_code, 401)
        self.assertEqual(client.get("/api/me/reports").status_code, 401)
        self.assertEqual(client.post("/api/reports", json={"zone_id": "27170102", "smell": "x", "strength": 2}).status_code, 422)
        self.assertEqual(client.post("/api/reports", json={"zone_id": "27170102", "smell": "burnt", "strength": 6}).status_code, 422)
        self.assertEqual(client.post("/api/reports", json={"zone_id": "27170102", "smell": "burnt", "strength": 2,
                                                           "memo": "가" * 201}).status_code, 422)

    def test_admin_only(self):
        client = TestClient(server.app)
        self.assertEqual(client.get("/api/admin/reports").status_code, 401)
        self.assertEqual(client.post("/api/admin/reports/handle", json={"ids": [1], "action": "apply"}).status_code, 401)
        self.assertEqual(client.post("/api/admin/reports/handle", json={"ids": [], "action": "apply"}).status_code, 422)
        self.assertEqual(client.get("/api/officer/odor-reports").status_code, 404)  # 구청 담당자에게는 제보 API가 없다

    def test_check_agent(self):
        from datetime import datetime
        from unittest.mock import patch
        from backend import report_check as rc
        now = datetime(2026, 12, 10, 12, tzinfo=rep.wind.KST)
        body = rep.Report(zone_id="z", smell="burnt", strength=2, memo="창문 열자 탄 냄새")
        mine = [{"zone_id": z, "created_at": "2026-12-10T11:30:00+09:00"} for z in ("a", "b", "c")]
        data = rc.facts(body, {"risk": 1, "wind_dir": 270, "wind_speed": 2.0}, mine, now, {"suspect": False, "items_over": []}, [["염색산단", 10]])
        self.assertEqual((data["recent_zones_1h"], data["recent_reports_24h"], data["forecast_level_now"]), (3, 3, 1))
        self.assertEqual((data["wind"], data["data_support"]), ("서풍 2.0m/s", "안 맞음"))  # 센서·바람·예보가 모두 안 맞음
        self.assertNotIn("user_id", data)  # 계정은 보내지 않는다
        with patch.object(rc, "ask_json", return_value=None):
            self.assertEqual(rc.check(data)["status"], "held")  # 답이 없으면 보류
        with patch.object(rc, "ask_json", return_value={"verdict": "suspect", "reason": "한 시간에 여러 동에서 제보했어요.", "reason_code": "duplicate"}):
            self.assertEqual((rc.check(data)["status"], rc.check(data)["reason_code"]), ("filtered", "duplicate"))
        with patch.object(rc, "ask_json", return_value={"verdict": "ok", "reason": "메모가 구체적이에요.", "reason_code": "other"}):
            self.assertIsNone(rc.check(data)["reason_code"])  # 걸러 내지 않으면 이유 종류를 저장하지 않는다

    def test_no_sensor_zone_checked_by_wind(self):
        from datetime import datetime
        from unittest.mock import patch
        from backend import report_check as rc
        now = datetime(2026, 12, 10, 12, tzinfo=rep.wind.KST)
        body = rep.Report(zone_id="z", smell="burnt", strength=3)
        calm = rc.facts(body, {"risk": 1, "wind_dir": 90, "wind_speed": 2.0}, [], now, None, [["염색산단", 5]])
        self.assertEqual(calm["data_support"], rc.WIND_ONLY)
        for ans in ({"verdict": "ok", "reason": "괜찮아요.", "reason_code": None},
                    {"verdict": "suspect", "reason": "자료와 안 맞아요.", "reason_code": "data_mismatch"}):
            with patch.object(rc, "ask_json", return_value=ans):
                self.assertEqual(rc.check(calm)["status"], "held")  # 바람이 안 맞으면 통과도 거름도 아닌 보류
        with patch.object(rc, "ask_json", return_value={"verdict": "suspect", "reason": "광고 글이에요.", "reason_code": "unrelated"}):
            self.assertEqual(rc.check(calm)["status"], "filtered")  # 메모가 장난·광고면 그대로 거른다
        blow = rc.facts(body, {"risk": 1, "wind_dir": 270, "wind_speed": 2.0}, [], now, None, [["염색산단", 62]])
        with patch.object(rc, "ask_json", return_value={"verdict": "ok", "reason": "바람 위쪽에 시설이 있어요.", "reason_code": None}):
            self.assertEqual((blow["data_support"], rc.check(blow)["status"]), ("맞음", "pending"))  # 바람이 맞으면 통과

    def test_check_agent_needs_reason_code_to_filter(self):
        from unittest.mock import patch
        from backend import report_check as rc
        data = {"wind": "자료 없음", "upwind_sources_percent": []}
        good = {"verdict": "suspect", "reason": "메모가 냄새와 상관없는 광고예요.", "reason_code": "unrelated"}
        seen = []
        with patch.object(rc, "ask_json", side_effect=lambda t, d, check, **k: seen.append(check) or None):
            rc.check(data)
        self.assertTrue(seen[0](good))
        self.assertFalse(seen[0]({**good, "reason_code": None}))        # 걸러 내면서 종류가 없음
        self.assertFalse(seen[0]({**good, "reason_code": "below_need"}))  # 기준 미달은 코드가 정한다

    def test_check_support(self):
        from backend import report_check as rc
        self.assertEqual(rc.support({"suspect": True}, [], 1), "맞음")                 # 센서가 냄새 의심
        self.assertEqual(rc.support(None, [["염색산단", 62]], 1), "맞음")             # 바람 위쪽에 배출원
        self.assertEqual(rc.support(None, [["염색산단", 5]], 1), "판단 어려움")       # 바람 자료가 없으면 판단 어려움
        self.assertEqual(rc.support(None, [["염색산단", 5]], 1, True), rc.WIND_ONLY)  # 센서 없는 동: 바람 위쪽에 배출원 없음
        self.assertEqual(rc.support(None, [["염색산단", 62]], 1, True), "맞음")
        self.assertEqual(rc.support({"suspect": None}, [], 2), "판단 어려움")         # 그 시각 센서 값이 아직 없음
        # 세기 1(냄새가 안 난다는 제보): 센서가 냄새를 못 잡았으면 맞음, 잡았으면 안 맞음
        self.assertEqual(rc.support({"suspect": False}, [["염색산단", 62]], 4, True, faint=True), "맞음")
        self.assertEqual(rc.support({"suspect": True}, [], 1, faint=True), "안 맞음")
        self.assertEqual(rc.support(None, [["염색산단", 62]], 4, True, faint=True), "판단 어려움")

    def test_auto_handle_waits_without_counted_people(self):
        from unittest.mock import MagicMock, patch
        db = MagicMock()
        with patch.object(rep, "recent", return_value={}):  # 세기 1 제보만 있으면 사람 수 0
            self.assertEqual(rep.auto_handle(db, "z", None, [])["status"], "pending")
        db.table.assert_not_called()  # 기준 미달이면 예보도 상태도 건드리지 않는다

    def test_auto_handle_needs_three_people(self):
        from unittest.mock import MagicMock, patch
        from datetime import datetime
        now, rows = datetime(2026, 12, 14, tzinfo=rep.wind.KST), [{"target_at": "t", "issued_at": "i", "risk": 1}]
        for people, want in ((1, "pending"), (2, "pending"), (3, "applied")):  # 2명으로는 예보를 올리지 않는다
            db = MagicMock()
            with patch.object(rep, "recent", return_value={"z": {"people": people, "target": 4}}):
                self.assertEqual(rep.auto_handle(db, "z", now, rows)["status"], want)

    def test_same_account_again_within_30_minutes(self):
        from datetime import datetime, timedelta
        now = datetime(2026, 12, 14, 11, 0, tzinfo=rep.wind.KST)
        at = lambda m: (now - timedelta(minutes=m)).isoformat()  # noqa: E731
        self.assertFalse(rep.again([{"id": 9, "created_at": at(0), "status": "pending"}], 9, now))  # 이번 제보뿐
        self.assertTrue(rep.again([{"id": 9, "created_at": at(0)}, {"id": 8, "created_at": at(20), "status": "applied"}], 9, now))
        self.assertFalse(rep.again([{"id": 9, "created_at": at(0)}, {"id": 8, "created_at": at(40), "status": "applied"}], 9, now))  # 30분 지남
        self.assertFalse(rep.again([{"id": 9, "created_at": at(0)}, {"id": 8, "created_at": at(5), "status": "canceled"}], 9, now))  # 한 번 취소하고 다시 낸 제보
        self.assertTrue(rep.again([{"id": i, "created_at": at(i), "status": "canceled"} for i in (7, 8)], 9, now))  # 취소를 되풀이하면 다시 낸 것이다

    @unittest.mock.patch.object(rep, "HOLD", True)
    def test_repeat_report_does_not_call_ai(self):
        """30분 안에 다시 낸 제보는 AI를 부르지 않고 보류한다. 처음 낸 제보는 AI가 본다."""
        from datetime import datetime
        from unittest.mock import MagicMock, patch
        at = datetime.now(rep.wind.KST).isoformat()
        for others, calls, want in (([], 1, "pending"), ([{"id": 8, "zone_id": "z", "created_at": at, "status": "pending"}], 0, "held")):
            db = MagicMock()
            db.rpc.return_value.execute.return_value.data = {"id": 9, "created_at": at, "updated_at": at, "smell": "food",
                                                             "strength": 2, "forecast_risk": 1, "occurred_at": at}
            db.table.return_value.select.return_value.eq.return_value.gt.return_value.execute.return_value.data = [
                {"id": 9, "zone_id": "z", "created_at": at, "status": "held"}, *others]
            ok = {"verdict": "ok", "reason": "r", "status": "pending", "reason_code": None}
            with patch.object(rep, "get_db", return_value=db), patch.object(rep, "current_user_id", return_value="a"), \
                    patch.object(rep, "window_rows", return_value=[]), patch.object(rep.report_check, "sensor_at", return_value=None), \
                    patch.object(rep.report_check, "check", return_value=ok) as ai, \
                    patch.object(rep, "auto_handle", return_value={"people": 1, "target": 2, "status": want}):
                self.assertEqual(TestClient(server.app).post("/api/reports", json={"zone_id": "z", "smell": "food", "strength": 2}).status_code, 200)
            self.assertEqual(ai.call_count, calls)
            self.assertEqual(db.table.return_value.update.call_args.args[0]["status"], want)

    @unittest.mock.patch.object(rep, "HOLD", False)
    def test_demo_does_not_hold(self):
        """시연 동안에는 모든 제보를 신뢰 가능으로 사람 수에 넣고, AI가 통과시킨 것이 아니면 이유에 적는다. 전에 보류된 제보도 다시 누르면 풀린다."""
        from datetime import datetime
        from unittest.mock import MagicMock, patch
        at = datetime.now(rep.wind.KST).isoformat()
        for updated, verdict, status, code in ((at, None, "held", None), (at, "unsure", "held", None),
                                               (at, "suspect", "filtered", "unrelated"), ("later", None, "held", None)):
            db = MagicMock()
            db.rpc.return_value.execute.return_value.data = {"id": 9, "created_at": at, "updated_at": updated, "smell": "food", "status": "held",
                                                             "strength": 5, "forecast_risk": 1, "occurred_at": at}
            db.table.return_value.select.return_value.eq.return_value.gt.return_value.execute.return_value.data = [
                {"id": i, "zone_id": "z", "created_at": at, "status": "pending"} for i in (8, 9)]
            with patch.object(rep, "get_db", return_value=db), patch.object(rep, "current_user_id", return_value="a"), \
                    patch.object(rep, "window_rows", return_value=[]), patch.object(rep.report_check, "sensor_at", return_value=None), \
                    patch.object(rep.report_check, "check", return_value={"verdict": verdict, "reason": "r", "status": status, "reason_code": code}), \
                    patch.object(rep, "auto_handle", return_value={"people": 1, "target": 5, "status": "pending"}):
                self.assertEqual(TestClient(server.app).post("/api/reports", json={"zone_id": "z", "smell": "food", "strength": 5}).status_code, 200)
            up = db.table.return_value.update.call_args.args[0]
            self.assertEqual((up["status"], up["ai_verdict"], up["reason_code"]), ("pending", "ok", None))
            self.assertIn("시연 설정", up["ai_reason"])

    def test_reapply_keeps_applied_reports_for_two_hours(self):
        from unittest.mock import MagicMock, patch
        from datetime import datetime
        now = datetime(2026, 12, 14, 11, 0, tzinfo=rep.wind.KST)
        db = MagicMock()
        q = db.table.return_value.select.return_value.eq.return_value.gt.return_value
        q.execute.return_value.data = [{"user_id": "a", "zone_id": "z", "strength": 3}]
        with patch.object(rep, "apply") as ap:
            rep.reapply(db, now)
        ap.assert_called_once_with(db, "z", 3, now)
        db.table.return_value.select.return_value.eq.return_value.gt.assert_called_with("handled_at", (now - rep.AHEAD).isoformat())

    def test_auto_handle_holds_without_forecast(self):
        from unittest.mock import MagicMock, patch
        from datetime import datetime
        db = MagicMock()
        with patch.object(rep, "recent", return_value={"z": {"people": 3, "target": 3}}):
            self.assertEqual(rep.auto_handle(db, "z", datetime(2026, 12, 10, tzinfo=rep.wind.KST), [])["status"], "held")
            self.assertEqual(rep.auto_handle(db, "z", datetime(2026, 12, 10, tzinfo=rep.wind.KST),
                                             [{"target_at": "t", "issued_at": "i", "risk": 1}])["status"], "applied")


    def test_admin_and_officer_new_apis_need_login(self):
        client = TestClient(server.app)
        self.assertEqual(client.get("/api/admin/usage").status_code, 401)
        self.assertEqual(client.get("/api/admin/officers").status_code, 401)
        self.assertEqual(client.post("/api/admin/officers", json={"login_id": "seogu_env_09", "password": "a" * 12}).status_code, 401)
        self.assertEqual(client.post("/api/admin/officers/active", json={"login_id": "seogu_env_09", "active": False}).status_code, 401)
        self.assertEqual(client.post("/api/officer/usage", json={"kind": "make"}).status_code, 401)
        self.assertEqual(client.post("/api/officer/usage", json={"kind": "x"}).status_code, 422)

    def test_officer_saves_a_sim_run(self):
        """시뮬레이션 「저장하기」: 담당자만 남길 수 있고, 범위를 벗어난 값은 받지 않는다. 바람 · 바꾼 것 · 결과를 나눠 sim_runs 표에 넣는다."""
        from unittest.mock import MagicMock, patch
        from backend import officers
        run = {"wind": {"mode": "fixed", "dir": 45, "speed": 1},
               "sites": [{"label": "염색산단 등록 공장 155곳", "s": 0, "e": 24, "on": 50, "off": 0}],
               "adds": [{"x": 10, "y": 20, "emit": 1000, "s": 8, "e": 20, "dong": "비산7동"}],
               "hours": [{"hour": 11, "dir": 45, "speed": 1}],
               "zones": [{"id": "27170510", "name": "비산7동", "before": [2], "after": [1]}]}
        client = TestClient(server.app)
        self.assertEqual(client.post("/api/officer/sims", json=run).status_code, 401)
        db = MagicMock()
        db.table.return_value.insert.return_value.execute.return_value.data = [{"id": 7}]
        with patch.object(officers, "current_officer_id", return_value="o"), patch.object(officers, "get_db", return_value=db):
            for bad in ({**run, "zones": [{**run["zones"][0], "after": [6]}]}, {**run, "adds": run["adds"] * 6}, {**run, "wind": {"mode": "x"}}, {**run, "hours": []}):
                self.assertEqual(client.post("/api/officer/sims", json=bad).status_code, 422)
            db.table.assert_not_called()
            self.assertEqual(client.post("/api/officer/sims", json=run).json(), {"ok": True, "id": 7})
        db.table.assert_called_once_with("sim_runs")
        row = db.table.return_value.insert.call_args.args[0]
        self.assertEqual(set(row), {"officer_id", "wind", "scenario", "result"})
        self.assertEqual((row["officer_id"], row["scenario"]["sites"][0]["on"], row["result"]["zones"][0]["after"]), ("o", 50, [1]))
        # 시뮬레이션 기록 화면: 담당자만 읽고, 새것부터 50개, 누가 저장했는지(officer_id)는 보내지 않는다
        self.assertEqual(client.get("/api/officer/sims").status_code, 401)
        db = MagicMock()
        q = db.table.return_value.select.return_value.order.return_value.limit
        q.return_value.execute.return_value.data = [{"id": 7}]
        with patch.object(officers, "current_officer_id", return_value="o"), patch.object(officers, "get_db", return_value=db):
            self.assertEqual(client.get("/api/officer/sims").json(), {"runs": [{"id": 7}]})
        db.table.return_value.select.assert_called_once_with("id,wind,scenario,result,created_at")
        db.table.return_value.select.return_value.order.assert_called_once_with("created_at", desc=True)
        q.assert_called_once_with(50)
        # 고른 기록 지우기: 담당자만, 번호를 하나 이상 50개까지
        self.assertEqual(client.post("/api/officer/sims/delete", json={"ids": [7]}).status_code, 401)
        db = MagicMock()
        with patch.object(officers, "current_officer_id", return_value="o"), patch.object(officers, "get_db", return_value=db):
            for bad in ({"ids": []}, {"ids": list(range(51))}, {"ids": ["x"]}, {}):
                self.assertEqual(client.post("/api/officer/sims/delete", json=bad).status_code, 422)
            db.table.assert_not_called()
            self.assertEqual(client.post("/api/officer/sims/delete", json={"ids": [7, 8]}).json(), {"ok": True})
        db.table.assert_called_once_with("sim_runs")
        db.table.return_value.delete.return_value.in_.assert_called_once_with("id", [7, 8])
        self.assertEqual(client.post("/api/admin/officers", json={"login_id": "A!", "password": "a" * 12}).status_code, 422)
        self.assertEqual(client.post("/api/admin/officers", json={"login_id": "seogu_env_09", "password": "short"}).status_code, 422)

    def test_dismissed_can_be_applied_again_but_not_dismissed_twice(self):
        from unittest.mock import MagicMock, patch
        db = MagicMock()
        db.table.return_value.select.return_value.in_.return_value.execute.return_value.data = [
            {"id": 1, "zone_id": "z", "strength": 2, "status": "dismissed"}]
        client = TestClient(server.app)
        with patch.object(rep, "current_admin_id", return_value="a"), patch.object(rep, "get_db", return_value=db),                 patch.object(rep, "window_rows", return_value=[]):
            self.assertEqual(client.post("/api/admin/reports/handle", json={"ids": [1], "action": "dismiss"}).status_code, 422)  # 이유 종류가 없다
            self.assertEqual(client.post("/api/admin/reports/handle", json={"ids": [1], "action": "dismiss", "reason": "x"}).status_code, 422)
            self.assertEqual(client.post("/api/admin/reports/handle", json={"ids": [1], "action": "dismiss", "reason": "duplicate"}).status_code, 409)
            r = client.post("/api/admin/reports/handle", json={"ids": [1], "action": "apply"})
            self.assertEqual(r.status_code, 409)  # 상태는 통과했고, 예보가 없어 반영만 막혔다
            self.assertIn("예보", r.json()["detail"])

    def test_withdraw_applied_report_restores_forecast(self):
        from unittest.mock import MagicMock, patch
        db = MagicMock()
        db.table.return_value.select.return_value.in_.return_value.execute.return_value.data = [
            {"id": 1, "zone_id": "z", "strength": 3, "status": "applied"}]
        client = TestClient(server.app)
        with patch.object(rep, "current_admin_id", return_value="a"), patch.object(rep, "get_db", return_value=db), \
                patch.object(rep, "unraise") as un, patch.object(rep, "reapply") as re_:
            self.assertEqual(client.post("/api/admin/reports/handle", json={"ids": [1], "action": "withdraw"}).status_code, 422)  # 이유 종류가 없다
            r = client.post("/api/admin/reports/handle", json={"ids": [1], "action": "withdraw", "reason": "data_mismatch"})
            self.assertEqual((r.status_code, r.json()["status"]), (200, "dismissed"))
            un.assert_called_once()
            re_.assert_called_once()  # 같은 동에 남은 반영 제보는 다시 얹는다
            db.table.return_value.select.return_value.in_.return_value.execute.return_value.data = [
                {"id": 1, "zone_id": "z", "strength": 3, "status": "pending"}]
            self.assertEqual(client.post("/api/admin/reports/handle", json={"ids": [1], "action": "withdraw", "reason": "other"}).status_code, 409)  # 반영된 제보만

    def test_unraise_puts_back_base_risk(self):
        from unittest.mock import MagicMock, patch
        from datetime import datetime
        db = MagicMock()
        rows = [{"target_at": "t1", "issued_at": "i", "risk": 3, "base_risk": 1}, {"target_at": "t2", "issued_at": "i", "risk": 2, "base_risk": 2}]
        with patch.object(rep, "window_rows", return_value=rows):
            rep.unraise(db, "z", datetime(2026, 12, 14, tzinfo=rep.wind.KST))
        db.table.return_value.update.assert_called_once_with({"risk": 1, "adjusted_at": None})  # 올라간 칸만


    def test_history_days_blocks_and_people(self):
        from datetime import datetime
        start = datetime(2026, 12, 9, tzinfo=rep.wind.KST)
        fc = [{"target_at": "2026-12-09T19:00:00+09:00", "risk": 3}, {"target_at": "2026-12-09T20:00:00+09:00", "risk": 4},
              {"target_at": "2026-12-09T10:00:00+00:00", "risk": 2}]  # UTC 10시 = 한국 19시
        reps = [{"user_id": "a", "occurred_at": "2026-12-09T19:10:00+09:00", "smell": "sewage"},
                {"user_id": "a", "occurred_at": "2026-12-09T19:20:00+09:00", "smell": "sewage"},  # 같은 계정이 다시 제보
                {"user_id": "b", "occurred_at": "2026-12-10T10:00:00+09:00", "smell": "chemical"},
                {"user_id": "b", "occurred_at": "2026-12-10T10:40:00+09:00", "smell": "chemical"},
                {"user_id": "d", "occurred_at": "2026-12-10T01:30:00+09:00", "smell": "food"},
                {"user_id": "c", "occurred_at": "2026-12-10T01:00:00+09:00", "smell": "food"}]
        d0, d1 = rep.history_days(fc, reps, start, 2)
        self.assertEqual(d0["blocks"][6], {"h": 18, "lv": 4, "people": 1, "kinds": ["하수·분뇨 냄새"]})  # 18~21시 칸: 가장 높은 단계, 같은 계정은 1명
        self.assertEqual((d0["top"], d0["total"], d0["kind"]), (4, 1, "하수·분뇨 냄새"))
        self.assertIsNone(d0["blocks"][0]["lv"])  # 예보가 없는 칸
        self.assertEqual(d0["hours"], [None] * 19 + [3, 4] + [None] * 3)  # 1시간 단계: 같은 시각이 둘이면 높은 쪽
        self.assertEqual((d1["top"], d1["total"], d1["blocks"][0]["people"]), (None, 3, 2))
        self.assertEqual(d1["kinds"], ["음식물 냄새", "화학약품 냄새"])  # 건수는 같아도 제보한 사람이 많은 냄새가 먼저
        self.assertEqual((d1["blocks"][3]["kinds"], d1["blocks"][7]["kinds"], d0["kinds"]), (["화학약품 냄새"], [], ["하수·분뇨 냄새"]))
        self.assertFalse(d0["recalc"])  # 발표 시각이 없는(그때 낸) 예보

    def test_history_days_marks_recalculated_day(self):
        """예보 시각이 지난 뒤 다시 계산해 채운 줄(발표 시각 > 예보 시각)이 있는 날만 recalc 로 표시한다."""
        from datetime import datetime
        start = datetime(2026, 11, 20, tzinfo=rep.wind.KST)
        fc = [{"target_at": "2026-11-20T09:00:00+09:00", "issued_at": "2026-12-15T16:00:00+09:00", "risk": 2},  # 나중에 다시 계산
              {"target_at": "2026-11-21T09:00:00+09:00", "issued_at": "2026-11-21T08:00:00+09:00", "risk": 3}]  # 미리 낸 예보
        d0, d1 = rep.history_days(fc, [], start, 2)
        self.assertEqual((d0["top"], d0["recalc"]), (2, True))
        self.assertEqual((d1["top"], d1["recalc"]), (3, False))


if __name__ == "__main__":
    unittest.main()

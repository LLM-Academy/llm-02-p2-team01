import os
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from backend import alerts as al, server
from scripts.live_server import KST

Z = "27170102"
NAMES = {Z: "비산동"}


def st(**kw):
    base = {"on": True, "places": [], "lv": 4, "what": {"before": True, "clear": True, "daily": False, "neigh": False},
            "lead": 60, "how": "browser", "quiet": True, "max": 3}
    return {**base, **kw}


def fc(now, risks, start=-1, adjusted=None, base=1):
    """now 의 시(hour) 기준 start 시간 전부터 한 시간마다 risk."""
    h = now.replace(minute=0, second=0, microsecond=0)
    return {Z: [{"t": h + timedelta(hours=start + i), "risk": r, "base_risk": base, "adjusted_at": adjusted} for i, r in enumerate(risks)]}


class PlanAlertsTest(unittest.TestCase):
    now = datetime(2026, 12, 9, 15, 7, tzinfo=KST)  # 수요일 오후

    def test_before_when_level_comes_within_lead(self):
        out = al.plan_alerts(st(), Z, fc(self.now, [2, 2, 4]), self.now, [], NAMES)
        self.assertEqual([m["kind"] for m in out], ["before"])
        self.assertIn("16시쯤 4단계", out[0]["text"])
        self.assertIn("창문", out[0]["text"])

    def test_before_is_always_on(self):
        off = st(what={"before": False, "clear": False, "daily": False, "neigh": False})
        self.assertEqual([m["kind"] for m in al.plan_alerts(off, Z, fc(self.now, [2, 2, 4]), self.now, [], NAMES)], ["before"])

    def test_no_before_when_already_high_or_sent_recently(self):
        self.assertEqual(al.plan_alerts(st(), Z, fc(self.now, [4, 4, 4]), self.now, [], NAMES), [])
        sent = [{"zone_id": Z, "kind": "before", "sent_at": self.now - timedelta(hours=1)}]
        self.assertEqual(al.plan_alerts(st(), Z, fc(self.now, [2, 2, 4]), self.now, sent, NAMES), [])

    def test_clear_when_level_drops(self):
        out = al.plan_alerts(st(), Z, fc(self.now, [4, 2, 2]), self.now, [], NAMES)
        self.assertEqual([m["kind"] for m in out], ["clear"])
        self.assertIn("환기", out[0]["text"])

    def test_old_quiet_setting_is_ignored(self):
        """없앤 야간 방해 금지(quiet: true)가 저장돼 있어도 밤에 고른 단계부터 알린다."""
        night = datetime(2026, 12, 9, 23, 7, tzinfo=KST)
        self.assertEqual(len(al.plan_alerts(st(quiet=True), Z, fc(night, [2, 2, 4]), night, [], NAMES)), 1)
        self.assertEqual(al.plan_alerts(st(quiet=True), Z, fc(night, [2, 2, 3]), night, [], NAMES), [])

    def test_daily_cap(self):
        sent = [{"zone_id": "x", "kind": "before", "sent_at": self.now - timedelta(hours=h)} for h in (1, 2, 3)]
        self.assertEqual(al.plan_alerts(st(), Z, fc(self.now, [2, 2, 4]), self.now, sent, NAMES), [])
        self.assertEqual(len(al.plan_alerts(st(max=0), Z, fc(self.now, [2, 2, 4]), self.now, sent, NAMES)), 1)

    def test_place_time_window_and_off(self):
        place = {"id": "p1", "name": "회사", "icon": "work", "zone": Z, "time": "night", "on": True}
        self.assertEqual(al.plan_alerts(st(places=[place]), None, fc(self.now, [2, 2, 4]), self.now, [], NAMES), [])
        self.assertEqual(al.plan_alerts(st(on=False), Z, fc(self.now, [2, 2, 4]), self.now, [], NAMES), [])

    def test_window_hours(self):
        hours = lambda **p: [h for h in range(24) if al.in_window(p, self.now.replace(hour=h))]  # noqa: E731
        self.assertEqual(hours(time="custom", from_h=7, to_h=9), [7, 8])
        self.assertEqual(hours(time="custom", from_h=22, to_h=6), [0, 1, 2, 3, 4, 5, 22, 23])  # 밤을 넘는 구간
        self.assertEqual(hours(time="custom", from_h=20, to_h=0), [20, 21, 22, 23])
        self.assertEqual(hours(time="always"), list(range(24)))  # 전에 저장한 설정에는 from_h 가 없다
        self.assertEqual(hours(time="night"), [*range(8), *range(18, 24)])

    def test_neighbour_reports_raise(self):
        s = st(what={"before": False, "clear": False, "daily": False, "neigh": True})
        out = al.plan_alerts(s, Z, fc(self.now, [4, 4], start=0, adjusted=self.now - timedelta(minutes=20)), self.now, [], NAMES)
        self.assertEqual([m["kind"] for m in out], ["neigh"])

    def test_reports_that_lower_the_forecast_are_not_called_a_raise(self):
        s = st(lv=2, what={"before": False, "clear": False, "daily": False, "neigh": True})
        low = fc(self.now, [2, 2], start=0, adjusted=self.now - timedelta(minutes=20), base=4)
        self.assertEqual(al.plan_alerts(s, Z, low, self.now, [], NAMES), [])

    def test_level_two(self):
        kinds = lambda risks: [(m["kind"], m["risk"]) for m in al.plan_alerts(st(lv=2), Z, fc(self.now, risks), self.now, [], NAMES)]  # noqa: E731
        self.assertEqual(kinds([1, 1, 2]), [("before", 2)])
        self.assertEqual(kinds([2, 1, 1]), [("clear", 1)])
        self.assertEqual(kinds([2, 2, 2]), [])               # 종일 2단계인 동에 되풀이해 보내지 않는다
        self.assertEqual(kinds([2, 2, 4]), [("before", 4)])  # 그래도 더 짙어지면 알린다

    def test_level_one_same_as_two(self):
        daily = {"before": True, "clear": True, "daily": True, "neigh": True}
        evening = self.now.replace(hour=18)
        for risks in ([1] * 30, [1, 1, 2], [2, 1, 1], [2, 2, 4]):
            one, two = (al.plan_alerts(st(lv=lv, what=daily), Z, fc(evening, risks), evening, [], NAMES) for lv in (1, 2))
            self.assertEqual(one, two)
        calm = al.plan_alerts(st(lv=1), Z, fc(self.now, [1, 1], start=1), self.now, [], NAMES)  # 지금 칸이 비어도 1단계로는 안 보낸다
        self.assertEqual(calm, [])

    def test_no_certain_words(self):
        out = al.plan_alerts(st(), Z, fc(self.now, [2, 2, 4]), self.now, [], NAMES)
        for w in ("무조건", "100%", "확실히", "보장"):
            self.assertNotIn(w, out[0]["text"])


class SendDueTest(unittest.TestCase):
    """보내기 전에 기록하고, 못 보내면 그 기록만 지운다."""

    def run_due(self, deliver):
        now = datetime(2026, 12, 14, 12, 7, tzinfo=KST)
        hour, log = now.replace(minute=0), []
        tables = {"alert_settings": [{"user_id": u, "settings": st()} for u in ("a", "b")],
                  "profiles": [{"id": u, "home_zone_id": Z} for u in ("a", "b")], "zones": [{"id": Z, "name": "비산동"}],
                  "latest_forecasts": [{"zone_id": Z, "target_at": (hour + timedelta(hours=i)).isoformat(), "risk": r, "base_risk": r,
                                        "adjusted_at": None} for i, r in ((0, 1), (1, 5))]}

        class Q:
            def __init__(self, name): self.name, self.rows, self.cut = name, log if name == "alert_log" else tables[name], False
            def __getattr__(self, _): return lambda *a, **k: self
            def insert(self, row): self.rows = [{**row, "id": len(log) + 1, "sent_at": now.isoformat()}]; log.extend(self.rows); return self
            def delete(self): self.cut = True; return self
            def eq(self, _, v):
                if self.cut: log[:] = [r for r in log if r["id"] != v]
                return self
            def execute(self): return type("R", (), {"data": list(self.rows)})
        db = type("Db", (), {"table": lambda _, n: Q(n)})()
        with patch.object(al, "get_db", return_value=db), patch.object(al, "deliver", side_effect=lambda d, u, *_: deliver(u, log)):
            try:
                return al.send_due(now), log
            except TimeoutError:
                return None, log

    def test_logged_before_sending(self):
        out, log = self.run_due(lambda u, log: log[-1]["user_id"] == u)
        self.assertEqual((out["sent"], [r["user_id"] for r in log]), (2, ["a", "b"]))

    def test_stop_in_the_middle_keeps_the_record(self):
        def stop(u, log):
            if u == "b":
                raise TimeoutError
            return True
        self.assertIn("a", [r["user_id"] for r in self.run_due(stop)[1]])  # 다음 시간에 a 에게 또 보내지 않는다

    def test_failed_send_is_not_recorded(self):
        out, log = self.run_due(lambda u, log: u == "b")
        self.assertEqual((out["sent"], [r["user_id"] for r in log]), (1, ["b"]))


class DeliverTest(unittest.TestCase):
    """기기 알림은 늘, 카카오톡은 더 고른 사람에게만"""

    def go(self, kakao, devices=1, token=True):
        db = MagicMock()
        rows = {"push_subscriptions": [{"endpoint": "https://p", "p256dh": "", "auth": ""}] * devices, "kakao_tokens": [{"user_id": "a", "token": "t"}] * token}
        db.table.side_effect = lambda n: MagicMock(**{"select.return_value.eq.return_value.execute.return_value.data": rows[n]})
        with patch.object(al, "push_send", return_value=True), patch.object(al, "kakao_send", return_value=True):
            return al.deliver(db, "a", kakao, "글")

    def test_kakao_is_extra(self):
        self.assertEqual(self.go(False), ["push"])
        self.assertEqual(self.go(True), ["push", "kakao"])
        self.assertEqual(self.go(True, devices=0), ["kakao"])
        self.assertEqual(self.go(True, devices=0, token=False), [])

    def test_old_choice_still_means_kakao(self):
        self.assertEqual([al.wants_kakao(s) for s in ({"how": "kakao"}, {"how": "browser"}, {"how": "kakao", "kakao": False}, {"how": "browser", "kakao": True}, {})],
                         [True, False, False, True, False])

    def test_demo_text_copies_the_forecast(self):
        t = datetime(2026, 12, 16, 21, tzinfo=KST)
        say = lambda *risks: al.demo_text("평리3동", [{"t": t + timedelta(hours=i), "risk": r} for i, r in enumerate(risks)])  # noqa: E731
        self.assertIn("22시쯤 4단계 짙음", say(2, 4, 3))
        self.assertIn("거의 없을 것으로 예측", say(1, 1))
        self.assertTrue(say(2, 4, 3).startswith("[평리3동] "))  # 진짜 알림과 같은 모양
        self.assertNotIn("단계 ", say())  # 자료가 없으면 단계를 지어내지 않는다


class AppPushTest(unittest.TestCase):
    """안드로이드 앱 알림(FCM)"""
    sub = {"endpoint": "fcm:abc", "p256dh": "", "auth": ""}

    def send(self, status):
        db = MagicMock()
        with patch.dict(os.environ, {"FCM_SERVICE_ACCOUNT": '{"project_id": "p"}'}), patch.object(al, "fcm_access", return_value="t"), \
                patch.object(al.requests, "post", return_value=MagicMock(status_code=status, ok=status == 200)) as post:
            return al.push_send(db, self.sub, "제목", "내용"), db, post

    def test_sent_to_device(self):
        ok, db, post = self.send(200)
        self.assertTrue(ok)
        self.assertEqual(post.call_args.kwargs["json"]["message"]["token"], "abc")
        db.table.assert_not_called()

    def test_gone_device_removed_but_error_kept(self):
        ok, db, _ = self.send(404)
        self.assertFalse(ok)
        db.table.return_value.delete.return_value.eq.assert_called_with("endpoint", "fcm:abc")
        ok, db, _ = self.send(500)
        self.assertFalse(ok)
        db.table.assert_not_called()

    def test_no_key(self):
        with patch.dict(os.environ):
            os.environ.pop("FCM_SERVICE_ACCOUNT", None)
            self.assertFalse(al.push_send(MagicMock(), self.sub, "제목", "내용"))

    def test_access_token_signed(self):
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding, rsa
        key = rsa.generate_private_key(65537, 2048)
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        res = MagicMock(json=lambda: {"access_token": "t"})
        with patch.dict(al._fcm_access, {"value": None}), patch.object(al.requests, "post", return_value=res) as post:
            self.assertEqual(al.fcm_access({"client_email": "a@b", "private_key": pem}), "t")
        msg, sig = post.call_args.kwargs["data"]["assertion"].rsplit(".", 1)
        key.public_key().verify(al.base64.urlsafe_b64decode(sig + "=="), msg.encode(), padding.PKCS1v15(), hashes.SHA256())


class AlertApiTest(unittest.TestCase):
    ok = {"on": True, "places": [{"id": "p1765400000000", "name": "회사", "icon": "work", "zone": Z, "time": "day", "on": True}],
          "lv": 4, "what": {"before": True, "clear": True, "daily": False, "neigh": False}, "lead": 60, "how": "kakao", "quiet": True, "max": 3}

    def test_need_login(self):
        c = TestClient(server.app)
        self.assertEqual(c.get("/api/me/alerts").status_code, 401)
        self.assertEqual(c.put("/api/me/alerts", json=self.ok).status_code, 401)
        self.assertEqual(c.post("/api/me/alerts/test").status_code, 401)
        self.assertEqual(c.post("/api/me/push", json={"endpoint": "https://push.example/x", "keys": {"p256dh": "a" * 30, "auth": "b" * 10}}).status_code, 401)
        self.assertEqual(c.post("/api/me/push/app", json={"token": "a" * 30}).status_code, 401)
        self.assertEqual(c.post("/api/me/kakao", json={"access_token": "a" * 20}).status_code, 401)
        self.assertEqual(c.delete("/api/me/kakao").status_code, 401)

    def test_levels_one_to_five(self):
        c = TestClient(server.app)
        with patch.object(al, "current_user_id", return_value="u1"), patch.object(al, "get_db", return_value=MagicMock()):
            got = [c.put("/api/me/alerts", json={**self.ok, "lv": lv}).status_code for lv in (0, 1, 2, 3, 4, 5, 6)]
        self.assertEqual(got, [422, 200, 200, 200, 200, 200, 422])

    def test_custom_hours(self):
        c, db = TestClient(server.app), MagicMock()
        old = self.ok["places"][0]
        with patch.object(al, "current_user_id", return_value="u1"), patch.object(al, "get_db", return_value=db):
            put = lambda **p: c.put("/api/me/alerts", json={**self.ok, "places": [{**old, **p}]}).status_code  # noqa: E731
            self.assertEqual(put(), 200)  # 예전 모양 그대로
            self.assertEqual(put(time="custom", from_h=22, to_h=6), 200)
            saved = db.table().upsert.call_args[0][0]["settings"]["places"][0]
            self.assertEqual((saved["time"], saved["from_h"], saved["to_h"]), ("custom", 22, 6))
            for bad in ({}, {"from_h": 7}, {"from_h": 7, "to_h": 24}, {"from_h": -1, "to_h": 9}, {"from_h": 7.5, "to_h": 9}, {"from_h": 7, "to_h": 7}):
                self.assertEqual(put(time="custom", **bad), 422, bad)

    def test_shape(self):
        c = TestClient(server.app)
        bad_zone = {**self.ok, "places": [{**self.ok["places"][0], "zone": "대구 서구 비산동 123"}]}
        self.assertEqual(c.put("/api/me/alerts", json=bad_zone).status_code, 422)  # 주소 글은 받지 않는다
        self.assertEqual(c.put("/api/me/alerts", json={**self.ok, "places": self.ok["places"] * 4}).status_code, 422)
        self.assertEqual(c.put("/api/me/alerts", json={**self.ok, "how": "sms"}).status_code, 422)
        self.assertEqual(c.post("/api/me/push", json={"endpoint": "http://x", "keys": {"p256dh": "a" * 30, "auth": "b" * 10}}).status_code, 422)


if __name__ == "__main__":
    unittest.main()

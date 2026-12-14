"""내 숨길 출석·포인트 계산(backend/points.py)"""
import unittest
from datetime import date, datetime, timedelta
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend import points, server
from scripts.live_server import KST


def days(start: date, n: int) -> list[date]:
    return [start + timedelta(days=i) for i in range(n)]


def rep(d: str, hm: str = "10:00") -> dict:
    return {"created_at": f"{d}T{hm}:00+09:00"}


class LedgerTest(unittest.TestCase):
    def test_attendance_and_streak_bonus(self):
        """출석 +10, 연속 7일째마다 +20, 30일째 +120. 하루 빠지면 연속은 처음부터"""
        h = points.ledger(days(date(2026, 11, 1), 30), [])
        self.assertEqual(sum(x["p"] for x in h if x["kind"] == "att"), 300)
        self.assertEqual([x["p"] for x in h if x["kind"] == "bonus"], [20, 20, 20, 20, 120])  # 7·14·21·28일째, 30일째
        broken = days(date(2026, 11, 1), 6) + days(date(2026, 11, 8), 7)  # 7일째 빠짐
        self.assertEqual([x["day"] for x in points.ledger(broken, []) if x["kind"] == "bonus"], [date(2026, 11, 14)])

    def test_report_reward_limits(self):
        """반영된 제보: 그날 첫 번째 +50, 두 번째 +100, 하루 2건, 한 달 450P 까지"""
        h = points.ledger([], [rep("2026-12-01", "09:00"), rep("2026-12-01", "10:00"), rep("2026-12-01", "11:00")])
        self.assertEqual([x["p"] for x in h], [50, 100])
        month = [rep(f"2026-12-{d:02d}", t) for d in range(1, 5) for t in ("09:00", "10:00")]  # 4일 × 150P = 600P
        self.assertEqual(sum(x["p"] for x in points.ledger([], month)), 450)

    def test_report_day_is_korean_time(self):
        """밤 11시 반(한국 시간)과 다음 날 0시 반은 다른 날"""
        h = points.ledger([], [{"created_at": "2026-12-01T14:30:00+00:00"}, {"created_at": "2026-12-01T15:30:00+00:00"}])
        self.assertEqual([x["p"] for x in h], [50, 50])


class SummaryTest(unittest.TestCase):
    def test_shape_streak_and_expiry(self):
        now = datetime(2026, 12, 14, 9, tzinfo=KST)
        d = days(date(2026, 12, 10), 5) + [date(2026, 11, 3), date(2025, 12, 1), date(2025, 12, 20)]
        s = points.summary(d, [rep("2026-12-12")], now)
        self.assertEqual(s["streak"], 5)
        self.assertTrue(s["today"])
        self.assertEqual(s["days"], [10, 11, 12, 13, 14])
        self.assertEqual(s["months"]["2026-11"], [3])
        self.assertEqual(s["att"], 70)  # 2025-12-01 은 1년이 지나 사라졌다: 5 + 1 + 1(2025-12-20) = 7일
        self.assertEqual(s["expiring"], 10)  # 2025-12-20 출석이 30일 안에 사라진다
        self.assertEqual(s["report"], 50)
        self.assertEqual(s["month"]["report"], 50)
        self.assertEqual(s["total"], s["att"] + s["bonus"] + s["report"])
        self.assertTrue(s["assumed"])
        self.assertEqual(points.streak_of(days(date(2026, 12, 10), 4), date(2026, 12, 14)), 4)  # 어제까지 이어졌으면 오늘 전이라도 연속
        self.assertEqual(points.streak_of(days(date(2026, 12, 10), 3), date(2026, 12, 14)), 0)


class RouteTest(unittest.TestCase):
    def setUp(self):
        self.c = TestClient(server.app)

    def test_login_required(self):
        for m, path in (("get", "/api/me/points"), ("post", "/api/me/attend"), ("delete", "/api/me")):
            self.assertEqual(getattr(self.c, m)(path).status_code, 401, path)

    def test_attend_once_a_day(self):
        db = MagicMock()
        with patch.object(points, "current_user_id", return_value="u1"), patch.object(points, "get_db", return_value=db), \
                patch.object(points, "load", return_value=([], [])):
            j = self.c.post("/api/me/attend", headers={"Authorization": "Bearer t"}).json()
        self.assertEqual(j["got"], 10)
        db.table.assert_called_with("attendance")
        today = datetime.now(KST).date()
        with patch.object(points, "current_user_id", return_value="u1"), patch.object(points, "get_db", return_value=db), \
                patch.object(points, "load", return_value=([today], [])):
            j = self.c.post("/api/me/attend", headers={"Authorization": "Bearer t"}).json()
        self.assertEqual(j["got"], 0)

    def test_leave_deletes_resident_only(self):
        db = MagicMock()
        db.table.return_value.select.return_value.eq.return_value.execute.return_value.data = [{"role": "officer"}]
        with patch.object(points, "current_user_id", return_value="u1"), patch.object(points, "get_db", return_value=db):
            self.assertEqual(self.c.delete("/api/me", headers={"Authorization": "Bearer t"}).status_code, 403)
            db.auth.admin.delete_user.assert_not_called()
            db.table.return_value.select.return_value.eq.return_value.execute.return_value.data = [{"role": "resident"}]
            self.assertEqual(self.c.delete("/api/me", headers={"Authorization": "Bearer t"}).status_code, 200)
            db.auth.admin.delete_user.assert_called_once_with("u1")


if __name__ == "__main__":
    unittest.main()

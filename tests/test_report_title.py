"""구청 현황 리포트 제목 — backend/report.py (2026-12-14 이찬영 요청, 이하영과 이야기함)

- 담당자가 리포트를 작성할 때 제목을 적으면 stats.title 에 남긴다. 적지 않으면 화면이 대상 기간과 대상 지역으로 제목을 만든다.
- 제목은 AI 글(종합 의견)에 주지 않는다.
- 발행된 현황 리포트의 제목은 작성한 담당자만 바꿀 수 있다(PATCH /api/officer/reports/{id}). 비우면 자동 제목으로 돌아간다.
  주간 리포트, 다른 담당자의 리포트, 작성자 기록이 없는 예전 리포트는 바꿀 수 없다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend import report, server
from scripts.live_server import KST
from test_report_scope_delete import ROWS, FakeDb

H = {"Authorization": "Bearer t"}


class TitleRuleTest(unittest.TestCase):
    def setUp(self):
        self.day = datetime.now(KST).date() - timedelta(days=2)

    def test_spaces_and_lines_become_one_space(self):
        self.assertEqual(report.Range(start=self.day, end=self.day, title="  평리동\n 점검  보고서 ").title, "평리동 점검 보고서")

    def test_blank_title_means_auto(self):
        self.assertIsNone(report.Range(start=self.day, end=self.day, title="   ").title)
        self.assertIsNone(report.Range(start=self.day, end=self.day).title)
        self.assertIsNone(report.Title(title="").title)

    def test_too_long_title_is_refused(self):
        self.assertEqual(len(report.Range(start=self.day, end=self.day, title="가" * report.TITLE_MAX).title), report.TITLE_MAX)
        with self.assertRaises(ValidationError):
            report.Range(start=self.day, end=self.day, title="가" * (report.TITLE_MAX + 1))
        with self.assertRaises(ValidationError):
            report.Title(title="가" * (report.TITLE_MAX + 1))


class MakeWithTitleTest(unittest.TestCase):
    def test_title_is_saved_but_not_given_to_ai(self):
        start = datetime(2026, 12, 9, tzinfo=KST)
        db = FakeDb(zones=ROWS, district_reports=[], latest_forecasts=[], reports=[])
        span = report.Range(start=start.date(), end=start.date(), title="12월 9일 가동 점검")
        seen = []  # AI 글을 부를 때 넘긴 집계(그때의 모습을 복사해 둔다)
        with patch.object(report, "get_db", return_value=db), patch.object(report, "write", side_effect=lambda kind, st: seen.append(dict(st))), \
                patch.object(report, "ensure_forecast"):
            row = report.make_report("current", datetime.now(KST), span, None, "o1")
        self.assertEqual(row["stats"]["title"], "12월 9일 가동 점검")
        self.assertNotIn("title", seen[0])  # AI 글에는 주지 않는다

    def test_no_title_leaves_stats_without_title(self):
        start = datetime(2026, 12, 9, tzinfo=KST)
        db = FakeDb(zones=ROWS, district_reports=[], latest_forecasts=[], reports=[])
        with patch.object(report, "get_db", return_value=db), patch.object(report, "write", return_value=None), \
                patch.object(report, "ensure_forecast"):
            row = report.make_report("current", datetime.now(KST), report.Range(start=start.date(), end=start.date()), None, "o1")
        self.assertNotIn("title", row["stats"])


class TitleApiTest(unittest.TestCase):
    def setUp(self):
        now = datetime.now(KST)
        self.day = (now.date() - timedelta(days=2)).isoformat()
        self.db = FakeDb(zones=[{**r, "active": True} for r in ROWS], district_reports=[
            {"id": 1, "kind": "current", "created_at": now.isoformat(), "stats": {"by": "o1", "range": {"start": self.day, "end": self.day}}},
            {"id": 2, "kind": "current", "created_at": now.isoformat(), "stats": {"by": "o2", "title": "남의 제목"}},
            {"id": 3, "kind": "weekly", "created_at": now.isoformat(), "stats": {}},
            {"id": 4, "kind": "current", "created_at": now.isoformat(), "stats": {}}])  # 작성자 기록이 없는 예전 리포트
        self.client = TestClient(server.app)
        self.patches = [patch.object(report, "get_db", return_value=self.db), patch.object(report, "current_officer_id", return_value="o1")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def stats(self, rid):
        return next(r for r in self.db.tables["district_reports"] if r["id"] == rid)["stats"]

    def test_create_passes_title(self):
        got = {}

        def fake(kind, now, span, scope, by):
            got["title"] = span.title
            return {"id": 7, "kind": "current", "stats": {"by": by, "title": span.title}}
        with patch.object(report, "make_report", side_effect=fake):
            # 1분 안에 같은 기간·범위로 만든 리포트 1(제목 없음)이 있어도, 제목이 다르면 새로 만든다
            r = self.client.post("/api/officer/reports", json={"start": self.day, "end": self.day, "title": " 가동 점검 "}, headers=H)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(got["title"], "가동 점검")
        self.assertEqual(r.json()["stats"]["title"], "가동 점검")
        self.assertNotIn("by", r.json()["stats"])

    def test_same_title_double_click_gives_the_same_report(self):
        with patch.object(report, "make_report", side_effect=AssertionError("두 번 누르면 새로 만들지 않는다")):
            r = self.client.post("/api/officer/reports", json={"start": self.day, "end": self.day}, headers=H)
        self.assertEqual(r.json()["id"], 1)

    def test_author_renames_own_current_report(self):
        r = self.client.patch("/api/officer/reports/1", json={"title": "  평리동 점검 결과 "}, headers=H)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["stats"]["title"], "평리동 점검 결과")
        self.assertTrue(r.json()["mine"])
        self.assertNotIn("by", r.json()["stats"])  # 작성자는 화면에 보내지 않는다
        self.assertEqual(self.stats(1)["by"], "o1")  # 작성자 기록은 그대로
        self.assertEqual(self.stats(1)["range"], {"start": self.day, "end": self.day})

    def test_blank_title_goes_back_to_auto(self):
        self.client.patch("/api/officer/reports/1", json={"title": "잠깐 제목"}, headers=H)
        r = self.client.patch("/api/officer/reports/1", json={"title": "  "}, headers=H)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("title", self.stats(1))

    def test_cannot_rename_others_weekly_or_old(self):
        for rid in (2, 3, 4):
            self.assertEqual(self.client.patch(f"/api/officer/reports/{rid}", json={"title": "바꿈"}, headers=H).status_code, 403)
        self.assertEqual(self.stats(2)["title"], "남의 제목")
        self.assertNotIn("title", self.stats(3))
        self.assertEqual(self.client.patch("/api/officer/reports/99", json={"title": "바꿈"}, headers=H).status_code, 404)

    def test_too_long_title_is_422(self):
        r = self.client.patch("/api/officer/reports/1", json={"title": "가" * (report.TITLE_MAX + 1)}, headers=H)
        self.assertEqual(r.status_code, 422)
        self.assertNotIn("title", self.stats(1))


if __name__ == "__main__":
    unittest.main()

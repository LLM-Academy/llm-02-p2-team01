"""구청 현황 리포트: 범위(구 하나 또는 동 여러 개)와 삭제(직접 작성한 현황 리포트만) — backend/report.py

- 범위를 고르면 그 동의 예측과 제보만 집계하고, 고른 범위를 stats.scope 에 남긴다.
- 작성자는 stats.by 에 남기되 화면에는 보내지 않고, 지금 담당자가 쓴 것인지(mine)만 알려 준다.
- 지우기는 작성한 담당자의 현황 리포트만 된다. 주간 리포트, 다른 담당자의 리포트, 작성자 기록이 없는 예전 리포트는 지울 수 없다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend import report, server
from scripts.live_server import KST

# 시험용 동 5곳(서구 3, 북구 2)과 지난 기록 때문에 남은 옛 동 1곳(active = false)
# 이웃 동 1곳(service = false, 예보 보기만)은 리포트에 들지 않는다
ROWS = [{"id": "z1", "name": "가동", "gu": "서구", "service": True}, {"id": "z2", "name": "나동", "gu": "서구", "service": True},
        {"id": "z3", "name": "다동", "gu": "서구", "service": True},
        {"id": "z4", "name": "라동", "gu": "북구", "service": True}, {"id": "z5", "name": "마동", "gu": "북구", "service": True}]
OLD = {"id": "old1", "name": "옛동", "gu": "서구", "active": False, "service": True}
NEAR = {"id": "nb1", "name": "이웃동", "gu": "서구", "active": True, "service": False}


class Res:
    def __init__(self, data): self.data = data


class FakeDb:
    """조건(eq, neq, in_, gte, lt 등)을 실제로 거르고, 넣기·고치기·지우기를 표에 반영하는 작은 가짜 DB."""
    def __init__(self, **tables): self.tables = {k: [dict(r) for r in v] for k, v in tables.items()}
    def table(self, name): return FakeQuery(self, name)


class FakeQuery:
    OPS = {"eq": lambda a, b: a == b, "neq": lambda a, b: a != b, "in_": lambda a, b: a in b,
           "gt": lambda a, b: a > b, "gte": lambda a, b: a >= b, "lt": lambda a, b: a < b, "lte": lambda a, b: a <= b}

    def __init__(self, db, name): self.db, self.name, self.conds, self.op, self.row, self.span = db, name, [], "select", None, None

    def __getattr__(self, name):
        if name in self.OPS:
            def where(col, val):
                self.conds.append((col, self.OPS[name], val))
                return self
            return where
        return lambda *a, **k: self  # select, order, limit

    def range(self, a, b):
        self.span = (a, b)
        return self

    def insert(self, row):
        self.op, self.row = "insert", row
        return self

    def delete(self):
        self.op = "delete"
        return self

    def update(self, row):
        self.op, self.row = "update", row
        return self

    def execute(self):
        rows = self.db.tables.setdefault(self.name, [])
        if self.op == "insert":
            row = {"id": len(rows) + 100, "created_at": datetime.now(KST).isoformat(), **self.row}
            rows.append(row)
            return Res([row])
        hit = [r for r in rows if all(c in r and op(r[c], v) for c, op, v in self.conds)]
        if self.op == "delete":
            self.db.tables[self.name] = [r for r in rows if r not in hit]
            return Res(hit)
        if self.op == "update":
            for r in hit:
                r.update(self.row)
            return Res(hit)
        return Res(hit[self.span[0]:self.span[1] + 1] if self.span else hit)


class ScopeTest(unittest.TestCase):
    def test_nothing_or_everything_is_all(self):
        self.assertIsNone(report.scope_of(None, None, ROWS))
        self.assertIsNone(report.scope_of(None, [], ROWS))
        self.assertIsNone(report.scope_of(None, [r["id"] for r in ROWS], ROWS))

    def test_gu_takes_every_zone_of_that_gu(self):
        self.assertEqual(report.scope_of("북구", None, ROWS), {"gu": "북구", "zones": ["z4", "z5"], "label": "북구 하단"})
        self.assertEqual(report.scope_of("서구", None, ROWS)["label"], "서구")

    def test_whole_gu_picked_by_zones_is_that_gu(self):
        self.assertEqual(report.scope_of(None, ["z3", "z1", "z2"], ROWS), {"gu": "서구", "zones": ["z1", "z2", "z3"], "label": "서구"})

    def test_few_zones_are_named_in_table_order(self):
        self.assertEqual(report.scope_of(None, ["z4", "z1"], ROWS), {"zones": ["z1", "z4"], "label": "가동 · 라동"})

    def test_many_zones_get_short_label(self):
        self.assertEqual(report.scope_of(None, ["z1", "z2", "z4", "z5"], ROWS)["label"], "가동 외 3곳")

    def test_unknown_zone_is_refused(self):
        with self.assertRaises(HTTPException) as c:
            report.scope_of(None, ["z1", "nope"], ROWS)
        self.assertEqual(c.exception.status_code, 400)

    def test_range_takes_gu_or_zones_not_both(self):
        day = datetime.now(KST).date() - timedelta(days=2)
        with self.assertRaises(ValidationError):
            report.Range(start=day, end=day, gu="서구", zones=["z1"])
        with self.assertRaises(ValidationError):
            report.Range(start=day, end=day, gu="중구")  # 예보하지 않는 구
        with self.assertRaises(ValidationError):
            report.Range(start=day, end=day, zones=[f"z{i}" for i in range(61)])


class ShownTest(unittest.TestCase):
    def test_author_is_hidden_and_only_own_current_is_mine(self):
        rows = [{"id": 1, "kind": "current", "stats": {"by": "o1"}}, {"id": 2, "kind": "current", "stats": {"by": "o2"}},
                {"id": 3, "kind": "weekly", "stats": {}}, {"id": 4, "kind": "current", "stats": {"range": {}}}]
        out = [report.shown(r, "o1") for r in rows]
        self.assertEqual([r["mine"] for r in out], [True, False, False, False])
        self.assertFalse(any("by" in r["stats"] for r in out))
        self.assertEqual(rows[0]["stats"], {"by": "o1"})  # 원래 줄은 건드리지 않는다


class MakeReportTest(unittest.TestCase):
    def test_scope_limits_counts_and_is_saved_with_author(self):
        start = datetime(2026, 12, 9, tzinfo=KST)
        at = (start + timedelta(hours=3)).isoformat()
        db = FakeDb(zones=[*ROWS, OLD], district_reports=[],
                    latest_forecasts=[{"zone_id": "z1", "target_at": at, "risk": 4}, {"zone_id": "z4", "target_at": at, "risk": 5}],
                    reports=[{"id": 1, "zone_id": "z1", "smell": "burnt", "status": "applied", "reason_code": None, "occurred_at": at, "is_virtual": False},
                             {"id": 2, "zone_id": "z4", "smell": "burnt", "status": "pending", "reason_code": None, "occurred_at": at, "is_virtual": False}])
        scope = report.scope_of(None, ["z1", "z2"], ROWS)
        span = report.Range(start=start.date(), end=start.date())
        with patch.object(report, "get_db", return_value=db), patch.object(report, "write", return_value=None) as w, \
                patch.object(report, "ensure_forecast", side_effect=AssertionError("지난 기간은 예보를 새로 만들지 않는다")):
            row = report.make_report("current", datetime.now(KST), span, scope, "o1")
        st = row["stats"]
        self.assertEqual(st["scope"], scope)
        self.assertEqual(st["by"], "o1")
        self.assertEqual(list(st["period"]["zones"]), ["가동"])  # 범위 밖(라동)의 예측은 빠진다
        self.assertEqual(st["period"]["reports"]["total"], 1)
        self.assertEqual(w.call_args.args[1]["scope"]["label"], "가동 · 나동")  # AI 글에도 범위를 알린다

    def test_write_names_the_area(self):
        tasks = []
        with patch.object(report, "for_llm", return_value={"표": {"가동": {}}}), \
                patch.object(report, "ask_json", side_effect=lambda task, *a, **k: tasks.append(task)):
            report.write("current", {"scope": {"label": "북구 하단"}})
            report.write("current", {})
        self.assertIn("북구 하단 악취 현황 보고서", tasks[0])
        self.assertIn("서구·북구 하단 악취 현황 보고서", tasks[1])


class ApiTest(unittest.TestCase):
    def setUp(self):
        now = datetime.now(KST)
        self.day = (now.date() - timedelta(days=2)).isoformat()
        self.db = FakeDb(zones=[{**r, "active": True} for r in ROWS] + [OLD, NEAR], district_reports=[
            {"id": 1, "kind": "current", "created_at": now.isoformat(), "stats": {"by": "o1", "range": {"start": self.day, "end": self.day}}},
            {"id": 2, "kind": "current", "created_at": now.isoformat(), "stats": {"by": "o2"}},
            {"id": 3, "kind": "weekly", "created_at": now.isoformat(), "stats": {}},
            {"id": 4, "kind": "current", "created_at": now.isoformat(), "stats": {}}])  # 작성자 기록이 없는 예전 리포트
        self.client = TestClient(server.app)
        self.patches = [patch.object(report, "get_db", return_value=self.db), patch.object(report, "current_officer_id", return_value="o1")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def ids(self):
        return [r["id"] for r in self.db.tables["district_reports"]]

    def test_list_hides_author(self):
        rows = self.client.get("/api/officer/reports", headers={"Authorization": "Bearer t"}).json()
        self.assertEqual({r["id"]: r["mine"] for r in rows}, {1: True, 2: False, 3: False, 4: False})
        self.assertFalse(any("by" in r["stats"] for r in rows))

    def test_delete_own_current_report(self):
        r = self.client.delete("/api/officer/reports/1", headers={"Authorization": "Bearer t"})
        self.assertEqual((r.status_code, r.json()), (200, {"ok": True, "id": 1}))
        self.assertEqual(self.ids(), [2, 3, 4])

    def test_cannot_delete_others_weekly_or_old(self):
        for rid in (2, 3, 4):
            self.assertEqual(self.client.delete(f"/api/officer/reports/{rid}", headers={"Authorization": "Bearer t"}).status_code, 403)
        self.assertEqual(self.client.delete("/api/officer/reports/99", headers={"Authorization": "Bearer t"}).status_code, 404)
        self.assertEqual(self.ids(), [1, 2, 3, 4])

    def test_create_with_gu_passes_scope_and_author(self):
        made = {}

        def fake(kind, now, span, scope, by):
            made.update(scope=scope, by=by)
            return {"id": 7, "kind": "current", "stats": {"by": by, "scope": scope}}
        with patch.object(report, "make_report", side_effect=fake):
            r = self.client.post("/api/officer/reports", json={"start": self.day, "end": self.day, "gu": "서구"}, headers={"Authorization": "Bearer t"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(made, {"scope": {"gu": "서구", "zones": ["z1", "z2", "z3"], "label": "서구"}, "by": "o1"})
        self.assertTrue(r.json()["mine"])
        self.assertNotIn("by", r.json()["stats"])

    def test_old_or_unknown_zone_is_refused(self):
        with patch.object(report, "make_report", side_effect=AssertionError("만들면 안 된다")):
            for zones in (["nope"], ["old1"]):  # 옛 법정동 번호도 받지 않는다
                r = self.client.post("/api/officer/reports", json={"start": self.day, "end": self.day, "zones": zones}, headers={"Authorization": "Bearer t"})
                self.assertEqual(r.status_code, 400)

    def test_same_request_in_a_minute_returns_own_report_only(self):
        with patch.object(report, "make_report", side_effect=AssertionError("방금 만든 것을 줘야 한다")):
            r = self.client.post("/api/officer/reports", json={"start": self.day, "end": self.day}, headers={"Authorization": "Bearer t"})
        self.assertEqual(r.json()["id"], 1)
        self.db.tables["district_reports"][0]["stats"]["by"] = "o2"  # 다른 담당자가 같은 기간을 만들었으면 새로 만든다
        with patch.object(report, "make_report", return_value={"id": 8, "kind": "current", "stats": {"by": "o1"}}) as m:
            r = self.client.post("/api/officer/reports", json={"start": self.day, "end": self.day}, headers={"Authorization": "Bearer t"})
        self.assertEqual(r.json()["id"], 8)
        m.assert_called_once()


if __name__ == "__main__":
    unittest.main()

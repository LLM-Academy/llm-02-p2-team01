"""오류가 났을 때도 예보와 제보가 남는지 확인한다."""
import json
import re
import shutil
import subprocess
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import forecast, server

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


class Table:
    """Supabase 흉내: 한 번에 1000줄까지만 준다."""

    def __init__(self, rows): self.rows, self.ab = rows, (0, 999)
    def select(self, *_): return self
    gte = order = select
    def range(self, a, b): self.ab = (a, min(b, a + 999)); return self
    def execute(self): return type("R", (), {"data": self.rows[self.ab[0]:self.ab[1] + 1]})


class ForecastTest(unittest.TestCase):
    def get(self, last, refresh):
        now = datetime.now(forecast.wind.KST)
        rows = [{"zone_id": f"z{z}", "target_at": (now + timedelta(hours=h)).isoformat(), "risk": 1} for h in range(20) for z in range(60)]
        db = type("Db", (), {"table": lambda _, name: Table(rows if name == "latest_forecasts" else [])})()
        with patch.object(forecast, "get_db", return_value=db), patch.object(forecast, "latest_issued", return_value=last), \
                patch.object(forecast, "refresh", side_effect=refresh), patch.object(forecast, "spots", return_value={}):
            return TestClient(server.app, raise_server_exceptions=False).get("/api/forecast")

    def test_every_hour_is_sent_past_1000_rows(self):
        zones = self.get(datetime.now(forecast.wind.KST), None).json()["zones"]
        self.assertEqual({len(z["hours"]) for z in zones}, {20})
        self.assertEqual(len(zones), 60)

    def test_old_forecast_is_sent_when_refresh_fails(self):
        old = datetime.now(forecast.wind.KST) - timedelta(hours=5)
        with self.assertLogs("backend.forecast", "ERROR"):
            r = self.get(old, RuntimeError("기상청 오류"))
        self.assertEqual((r.status_code, r.json()["issued_at"]), (200, old.isoformat()))
        self.assertEqual(self.get(None, RuntimeError("기상청 오류")).status_code, 500)  # 줄 예보가 하나도 없으면 오류


class ReportTest(unittest.TestCase):
    def test_new_report_waits_for_check(self):
        """submit_report 를 마지막으로 고친 SQL 은 새 제보를 보류로 넣는다(확인 전 제보는 사람 수에 안 들어간다)."""
        sql = [t for p in sorted((ROOT / "supabase" / "migrations").glob("*.sql"))
               if "function public.submit_report(" in (t := p.read_text(encoding="utf-8"))][-1]
        self.assertRegex(re.sub(r"\s+", " ", sql), r"is_virtual, status\) values \(.*, 'held'\) returning")

    def test_resend_does_not_cancel_first(self):
        js = (ROOT / "prototype" / "resident.js").read_text(encoding="utf-8")
        body = js[js.index("async function submitReport("):]
        self.assertNotIn(".cancel(", body[:body.index("\n}\n")])  # 먼저 취소하면 보내다 실패했을 때 제보가 사라진다


@unittest.skipUnless(NODE, "node 가 없어 건너뛴다")
class NowForecastTest(unittest.TestCase):
    def test_old_record_is_not_shown_as_now(self):
        """지금 바람을 받기 전이나 못 받았을 때 비교·상세가 data.js 의 지난 기록을 "지금"으로 그리지 않는다."""
        js = (ROOT / "prototype" / "resident.js").read_text(encoding="utf-8")
        pick = "\n".join(l for l in js.splitlines() if l.startswith(("let srvDone", "const noNow = ")))
        run = """
const S = { live: false }; let SRV = null; const out = [];
out.push(noNow()); SRV = {}; out.push(noNow()); S.live = true; out.push(noNow());
SRV = null; out.push(noNow()); srvDone = true; out.push(noNow()); S.live = false; noWind = true; out.push(noNow());
console.log(JSON.stringify(out));"""
        out = subprocess.run([NODE, "-e", pick + run], capture_output=True, text=True, encoding="utf-8", check=True).stdout
        self.assertEqual(json.loads(out), ["wait", "wait", "", "wait", "", "none"])
        self.assertIn("noNow() ? $(", js)  # 비교·상세를 그리기 전에 묻는다


@unittest.skipUnless(NODE, "node 가 없어 건너뛴다")
class HistoryTest(unittest.TestCase):
    def test_failed_load_is_not_repeated(self):
        js = (ROOT / "prototype" / "history.js").read_text(encoding="utf-8")
        run = """
let n = 0; const el = { innerHTML: "" }, S = { zone: "a" }, $ = () => el;
globalThis.fetch = () => ++n > 50 ? new Promise(() => {}) : Promise.resolve({ ok: false });
const wait = () => new Promise(r => setTimeout(r, 50));
(async () => { renderHistory(); await wait(); const first = n, msg = el.innerHTML; S.zone = "b"; renderHistory(); await wait();
  S.zone = "a"; renderHistory(); await wait(); console.log(JSON.stringify([first, n, msg.includes("불러오지 못했어요")])); })();"""
        out = subprocess.run([NODE, "-e", js + run], capture_output=True, text=True, encoding="utf-8", check=True).stdout
        self.assertEqual(json.loads(out), [1, 3, True])  # 한 번만 부르고, 동을 바꾸면 다시 부른다

    def test_day_keeps_hourly_levels(self):
        """서버의 1시간 단계(hours)를 그대로 쓴다. 빠지면 3시간 칸의 가장 높은 단계로 대신 그려 짧게 옅어진 때가 사라진다."""
        js = (ROOT / "prototype" / "history.js").read_text(encoding="utf-8")
        run = """const d = hsDate(1), hours = Array(24).fill(2); hours[19] = 1;
HS.data.a = { [hsKey(d)]: { hours, blocks: [], top: 2, total: 0, kinds: [] } }; console.log(hsDay("a", d).hours[19]);"""
        out = subprocess.run([NODE, "-e", js + run], capture_output=True, text=True, encoding="utf-8", check=True).stdout
        self.assertEqual(out.strip(), "1")

    def test_hour_strip_reads_same_level_run(self):
        """시간 칸을 누르면 같은 단계가 이어지는 처음과 끝을 말한다. 하루의 첫 시각과 마지막 시각도 맞아야 한다."""
        js = (ROOT / "prototype" / "history.js").read_text(encoding="utf-8")
        run = """const h = [...Array(6).fill(1), ...Array(6).fill(null), 3, 3, 4, ...Array(9).fill(2)];
console.log(JSON.stringify([hsRun(h, 0), hsRun(h, 8), hsRun(h, 13), hsRun(h, 23), hsRun(Array(24).fill(1), 5)]));"""
        out = subprocess.run([NODE, "-e", js + run], capture_output=True, text=True, encoding="utf-8", check=True).stdout
        self.assertEqual(json.loads(out), [[0, 6], [6, 12], [12, 14], [15, 24], [0, 24]])


if __name__ == "__main__":
    unittest.main()

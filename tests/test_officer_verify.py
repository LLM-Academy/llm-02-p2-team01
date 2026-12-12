"""구청 화면 "예측 검증" 칸: /api/verification 결과를 어떻게 보여 주는지 본다(화면 코드의 약속 확인).

실행: .venv/bin/python -m unittest discover -s tests
"""
import json
import os
import shutil
import subprocess
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")
NODE = shutil.which("node") or next((p for p in [os.path.expanduser("~/.local/node/bin/node")] if os.path.exists(p)), None)


def render(v) -> str:
    i = HTML.index("let VER;")
    code = HTML[i:HTML.index("async function loadVer(", i)]
    src = ("const escH = t => String(t ?? '').replace(/[&<>\"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '\"': '&quot;' })[c]);\n"
           "const mdhm = d => 'T(' + d + ')';\n" + code +
           f"\nconst v = {json.dumps(v) if v is not None else 'null'};\nconsole.log(JSON.stringify(verifyHtml(v === 'UNDEF' ? undefined : v)));")
    return json.loads(subprocess.run([NODE, "-e", src], capture_output=True, text=True, check=True).stdout)


def live(created_at: datetime) -> dict:
    return {"live": {"period_start": "2026-12-05T01:25:11+00:00", "period_end": "2026-12-12T01:25:11+00:00", "created_at": created_at.isoformat(),
                     "metrics": {"n": 1000, "events": 121, "event_rate": 0.121,
                                 "model": {"auc": 0.572, "accuracy": 0.814, "hit_rate": 0.107, "false_alarm": 0.857},
                                 "never": {"accuracy": 0.879, "hit_rate": 0.0, "false_alarm": None},
                                 "persistence": {"n": 497, "accuracy": 0.811, "hit_rate": 0.288, "false_alarm": 0.792},
                                 "groups": {"예보 시간:12시간 이상": {"n": 268, "bias": -0.104, "obs_rate": 0.108, "pred_rate": 0.004},
                                            "예보 시간:0~2시간": {"n": 176, "bias": 0.142, "obs_rate": 0.131, "pred_rate": 0.273},
                                            "낮밤:낮": {"n": 576, "bias": -0.009, "obs_rate": 0.097, "pred_rate": 0.089},
                                            "풍향:북": {"n": 9, "bias": 0.333, "obs_rate": 0.0, "pred_rate": 0.333},
                                            "풍향:북서": {"n": 904, "bias": -0.028, "obs_rate": 0.116, "pred_rate": 0.088}}},
                     "content": {"grade": "보통", "summary": "AI가 쓴 요약", "advice": "AI가 쓴 고칠 점", "claims": []},
                     "meta": {"rule_grade": "보통", "grade_match": True}},
            "backtest": None}


@unittest.skipUnless(NODE, "node 가 없어 화면 확인을 건너뛴다")
class VerifyCardTest(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)

    def test_code_numbers_and_grade(self):
        h = render(live(self.now))
        for t in ("1,000칸", "121칸(12.1%)", ">10.7%<", ">85.7%<", ">0.57<", "그대로 예측 28.8%", "그대로 예측 79.2%", 'class="grade ">보통<'):
            self.assertIn(t, h)

    def test_ai_text_is_not_shown(self):
        h = render(live(self.now))
        self.assertNotIn("AI가 쓴", h)

    def test_source_is_shown(self):
        for v in (live(self.now), None, "UNDEF", {"live": None, "backtest": None}):
            self.assertIn("출처: 대구광역시 서구청 대기정보시스템", render(v))

    def test_groups_order_and_small_groups_dropped(self):
        h = render(live(self.now))
        self.assertNotIn(">북풍<", h)  # 9칸이라 뺀다
        self.assertLess(h.index("0~2시간 앞 예보"), h.index("12시간 이상 앞 예보"))
        self.assertLess(h.index("12시간 이상 앞 예보"), h.index(">낮<"))
        self.assertLess(h.index(">낮<"), h.index("북서풍"))
        self.assertIn('<span class="off">많이 예보 +14.2%p</span>', h)
        self.assertIn('<span class="off">적게 예보 -10.4%p</span>', h)
        self.assertIn('비슷 <span class="dash">-0.9%p</span>', h)

    def test_stale_note(self):
        self.assertNotIn('class="stale"', render(live(self.now)))
        self.assertIn("마지막 채점이 7시간 전이에요", render(live(self.now - timedelta(hours=7, minutes=5))))

    def test_empty_states(self):
        self.assertIn("검증 결과를 불러오고 있어요", render("UNDEF"))
        self.assertIn("검증 결과를 불러오지 못했어요", render(None))
        self.assertIn("검증 기록 없음", render({"live": None, "backtest": None}))

    def test_no_absolute_words(self):
        h = render(live(self.now))
        for w in ("무조건", "100%", "확실히", "보장"):
            self.assertNotIn(w, h)


class WiringTest(unittest.TestCase):
    def test_card_sits_under_hourly_table_and_loads(self):
        self.assertIn("legend() + verifyHtml(VER);", HTML)
        self.assertIn('fetch("/api/verification"', HTML)
        self.assertIn("loadVer(); setInterval(loadVer,", HTML)


if __name__ == "__main__":
    unittest.main()

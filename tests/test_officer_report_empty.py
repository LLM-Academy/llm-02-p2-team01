"""구청 화면 리포트 탭이 비어 있을 때: 다음 주간 리포트 시각(매주 월요일 9시, 한국 시간)을 맞게 고르고, 가짜 리포트 없이 안내만 보여 주는지 본다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")
NODE = shutil.which("node") or next((p for p in [os.path.expanduser("~/.local/node/bin/node")] if os.path.exists(p)), None)


def body(name: str) -> str:
    i = HTML.index(f"function {name}(")
    return HTML[i:HTML.index("\nfunction ", i + 1)]


def next_weekly(utc_iso: str) -> str:
    src = body("nextWeekly")  # 다음 function 전까지라 weeklyLabel 도 함께 담긴다
    js = src + f"\nconsole.log(JSON.stringify(weeklyLabel(nextWeekly(new Date({json.dumps(utc_iso)})))));"
    return json.loads(subprocess.run([NODE, "-e", js], capture_output=True, text=True, check=True).stdout)


@unittest.skipUnless(NODE, "node 가 없어 계산 확인을 건너뛴다")
class NextWeeklyTest(unittest.TestCase):
    def test_friday_goes_to_next_monday(self):
        self.assertEqual(next_weekly("2026-12-11T05:00:00Z"), "12월 14일(월) 9시")  # 12/11(금) 14시

    def test_monday_before_nine_is_today(self):
        self.assertEqual(next_weekly("2026-12-13T23:30:00Z"), "12월 14일(월) 9시")  # 12/14(월) 8시 30분

    def test_monday_after_nine_is_next_week(self):
        self.assertEqual(next_weekly("2026-12-14T00:00:00Z"), "12월 21일(월) 9시")  # 12/14(월) 9시 정각

    def test_sunday_late_night_kst(self):
        self.assertEqual(next_weekly("2026-12-27T14:59:00Z"), "12월 28일(월) 9시")  # 12/27(일) 23시 59분

    def test_crosses_year(self):
        self.assertEqual(next_weekly("2026-12-29T03:00:00Z"), "1월 4일(월) 9시")


class EmptyDocTest(unittest.TestCase):
    def test_empty_report_uses_guide_not_fake_report(self):
        self.assertIn(": LOADING ? `<section class=\"card doc\"><div class=\"empty\">${none}</div></section>` : emptyDoc(wk))", HTML)

    def test_guide_has_no_numbers_from_data(self):
        # 안내 칸은 리포트 집계(repStats)나 예측 자료를 읽지 않는다
        self.assertNotIn("repStats", body("emptyDoc"))
        self.assertNotIn("REPORTS", body("emptyDoc"))


if __name__ == "__main__":
    unittest.main()

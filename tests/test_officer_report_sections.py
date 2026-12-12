"""구청 리포트 절 구성과 "숨길에 접수된 악취 제보 현황" 문장, 숫자 효과가 붙는 자리를 본다(화면 코드의 약속 확인).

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


def chunk(start: str, end: str) -> str:
    i = HTML.index(start)
    return HTML[i:HTML.index(end, i)]


def run(expr: str):
    src = (chunk("function repCounts(", "function repHtml(")
           + "\nconst numList = xs => xs.map(x => x.n + ':' + x.text).join('|');\n"
           + f"console.log(JSON.stringify({expr}));")
    return json.loads(subprocess.run([NODE, "-e", src], capture_output=True, text=True, check=True).stdout)


OLD = {"total": 5, "smells": {"하수 냄새": 3, "기타": 2},
       "rows": [{"n": "비산동", "count": 4, "applied": 3}, {"n": "평리동", "count": 1, "applied": 0}]}
NEW = {**OLD, "total": 7, "status": {"applied": 3, "dismissed": 2, "filtered": 1, "held": 1},
       "reasons": {"dismissed": {"기준에 못 미침": 2}, "filtered": {"바람 방향과 맞지 않음": 1}}}


class SectionsTest(unittest.TestCase):
    def test_no_ai_opinion_section(self):
        self.assertNotIn('h: "분석 의견', HTML)
        self.assertNotIn("c.summary", HTML)

    def test_outlook_and_suspects_are_one_section(self):
        self.assertIn('h: "현재 상황·전망 및 의심 구역 참고"', HTML)
        self.assertNotIn('h: "의심 구역 참고"', HTML)

    def test_reports_section_is_last(self):
        body = chunk("function repParts(", "function repCounts(")
        self.assertLess(body.index('h: "악취 예측 현황"'), body.index("out.push(repsPart(x.reps))"))
        self.assertLess(body.index('"현재 상황·전망 및 의심 구역 참고"'), body.index("out.push(repsPart(x.reps))"))


    def test_now_line_only_in_outlook(self):
        """'현재 3단계 이상 예측' 줄은 3절에만 둔다(요약과 겹치지 않게)."""
        body = chunk("function repParts(", "function repCounts(")
        summary = body[body.index('out.push({ h: "요약"'):body.index('out.push({ h: "악취 예측 현황"')]
        self.assertNotIn("nowPt", summary)
        self.assertIn("nowPt", body[body.index("const outlook = "):body.index("const sus = ")])

@unittest.skipUnless(NODE, "node 가 없어 문장 확인을 건너뛴다")
class ReportsPartTest(unittest.TestCase):
    def test_current_server_counts(self):
        p = run(f"repsPart({json.dumps(OLD)})")
        self.assertEqual(p["h"], "숨길에 접수된 악취 제보 현황")
        self.assertEqual(p["pts"][0], "접수 5건 중 예보 반영 3건, 반영하지 않음 2건입니다.")
        self.assertTrue(any("아직 서버에서 받지 못했습니다" in t for t in p["pts"]))

    def test_split_counts_and_reasons(self):
        p = run(f"repsPart({json.dumps(NEW)})")
        self.assertEqual(p["pts"][0], "접수 7건 중 예보 반영 3건, 숨길 관리자가 반영하지 않은 제보 2건, AI가 걸러 낸 제보 1건, 처리 중·보류 1건입니다.")
        self.assertIn("숨길 관리자가 반영하지 않은 이유: 기준에 못 미침 2건", p["pts"])
        self.assertIn("AI가 걸러 낸 이유: 바람 방향과 맞지 않음 1건", p["pts"])

    def test_missing_reason_is_said(self):
        p = run(f"repsPart({json.dumps({**NEW, 'reasons': {}})})")
        self.assertIn("숨길 관리자가 반영하지 않은 이유: 이유가 기록되지 않았습니다.", p["pts"])

    def test_no_reports(self):
        p = run('repsPart({"total": 0, "rows": [], "smells": {}})')
        self.assertEqual(p["pts"], ["대상 기간에 숨길에 접수된 제보가 없습니다."])

    def test_count_up_skips_dates(self):
        out = run('cnt("12월 14일 최고 4단계, 4단계 이상 12시간, 접수 5건")')
        self.assertNotIn('data-n="12">12</span>월', out)
        self.assertIn('<span class="cnt" data-n="4">4</span>단계', out)
        self.assertIn('<span class="cnt" data-n="12">12</span>시간', out)
        self.assertIn('<span class="cnt" data-n="5">5</span>건', out)


class EffectsTest(unittest.TestCase):
    def test_effects_play_once_for_fresh_report(self):
        self.assertIn("CUR.fresh = S.rep;", HTML)
        self.assertIn("CUR.fresh = null; PLAY = { stop: false }; playDoc(", HTML)

    def test_reduced_motion_skips_typing(self):
        self.assertIn('if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;', HTML)


if __name__ == "__main__":
    unittest.main()

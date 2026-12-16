"""구청 리포트 절 구성과 "숨길에 접수된 악취 제보 현황"·"종합 의견" 문장, 숫자 효과가 붙는 자리를 본다(화면 코드의 약속 확인).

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


def line(start: str) -> str:
    """start 로 시작하는 한 줄(상수 하나)."""
    return chunk(start, "\n")


def run(expr: str, pre: str = "", end: str = "function repHtml("):
    """repCounts 부터 end 앞까지의 화면 코드를 node 로 돌린다. pre: 그 앞에 둘 코드(빠진 함수 대신 쓰는 것)."""
    src = (pre + "\n" + chunk("function repCounts(", end)
           + "\nconst numList = xs => xs.map(x => x.n + ':' + x.text).join('|');\n"
           + f"console.log(JSON.stringify({expr}));")
    return json.loads(subprocess.run([NODE, "-e", src], capture_output=True, text=True, check=True).stdout)


# repHtml·repText 를 절(repParts)만 바꿔 돌릴 때 쓰는 빈 집계와 머리글. escH·AI_TAG 는 화면 코드 그대로 쓴다
DOC_PRE = ("const repStats = () => ({ wk: false, rows: [], tot: 0, prev: null, next: null, days: null, none: false, reps: null });\n"
           "const repTitle = () => '보고서', repSpan = () => '기간', mdhm = () => '작성 시각', areaText = () => '지역';\n"
           "const docBtns = () => '', kpi = () => '', signed = String, TAG = { pred: '' }, repNotes = () => [];\n"
           + line("const escH") + "\n" + line("const AI_TAG") + "\n")


def doc(fn: str, parts: list) -> str:
    pre = DOC_PRE + f"const repParts = () => {json.dumps(parts, ensure_ascii=False)};"
    return run(f"{fn}({{ stats: {{}}, created_at: '2026-12-13T00:00:00Z' }})", pre, end="\n/* ── 리포트 탭")


def notes(rep: dict) -> list:
    pre = "const repStats = () => ({ reps: null });\n" + chunk("const repNotes = ", "\n];") + "\n];"
    return run(f"repNotes({json.dumps(rep, ensure_ascii=False)})", pre)


OLD = {"total": 5, "smells": {"하수 냄새": 3, "기타": 2},
       "rows": [{"n": "비산동", "count": 4, "applied": 3}, {"n": "평리동", "count": 1, "applied": 0}]}
NEW = {**OLD, "total": 7, "status": {"applied": 3, "dismissed": 2, "filtered": 1, "held": 1},
       "reasons": {"dismissed": {"기준에 못 미침": 2}, "filtered": {"바람 방향과 맞지 않음": 1}}}
LINKS = ["비산동은 대상 기간 예측이 가장 길었고 접수된 제보도 같은 방향을 가리킵니다.",
         "평리동은 예측이 있었으나 접수된 제보는 없어 추이를 확인할 필요가 있습니다."]


class SectionsTest(unittest.TestCase):
    def test_old_ai_analysis_not_shown(self):
        """예전 리포트의 '분석 의견'(content 의 summary·changes·now, AI가 숫자를 옮겨 쓴 글)은 싣지 않는다(2026-12-13 확인)."""
        self.assertNotIn('h: "분석 의견', HTML)
        self.assertNotIn("c.summary", HTML)
        self.assertNotIn("content.summary", HTML)

    def test_outlook_and_suspects_are_one_section(self):
        self.assertIn('h: "현재 상황·전망 및 의심 구역 참고"', HTML)
        self.assertNotIn('h: "의심 구역 참고"', HTML)

    def test_section_order(self):
        """악취 예측 현황 → 현재 상황·전망 → 숨길 접수 제보 현황 → 종합 의견(AI). 종합 의견은 앞 절들을 이어 읽으므로 맨 끝이다."""
        body = chunk("function repParts(", "function repCounts(")
        reps, ai = body.index("out.push(repsPart(x.reps))"), body.index("out.push(ai)")
        self.assertLess(body.index('h: "악취 예측 현황"'), reps)
        self.assertLess(body.index('"현재 상황·전망 및 의심 구역 참고"'), reps)
        self.assertLess(reps, ai)
        # 시뮬레이션(가정)은 종합 의견이 읽지 않은 계산이라 그 뒤에 따로 둔다(2026-12-16 이건협 요청)
        self.assertNotIn("out.push(", body[ai + 1:].replace("out.push(sp)", ""))
        self.assertLess(ai, body.index("out.push(sp)"))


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


@unittest.skipUnless(NODE, "node 가 없어 문장 확인을 건너뛴다")
class AiOpinionTest(unittest.TestCase):
    """종합 의견(AI 작성, content.links): 글이 있을 때만 맨 끝 절로 싣고, 'AI 작성' 표시를 붙이고, 화면에서는 escape 한다."""
    PARTS = [{"h": "요약", "pts": ["예측 4단계(짙음) 이상 시간: 동별 합계 12시간입니다."]},
             {"h": "종합 의견", "ai": True, "pts": ['<b>비산동</b>은 "예측"이 길었습니다.', LINKS[1]]}]

    def test_links_make_the_section(self):
        self.assertEqual(run(f"aiPart({json.dumps({'content': {'links': LINKS}}, ensure_ascii=False)})"),
                         {"h": "종합 의견", "ai": True, "pts": LINKS})

    def test_no_section_without_links(self):
        olds = [None, {}, {"links": []}, {"links": ["", "  "]}, {"links": "글 하나"},
                {"summary": ["예전 요약"], "changes": ["예전 변화"], "now": ["예전 전망"]}]  # 마지막: 예전 형식(분석 의견)
        for content in olds:
            with self.subTest(content=content):
                self.assertIsNone(run(f"aiPart({json.dumps({'content': content}, ensure_ascii=False)})"))

    def test_html_has_tag_and_escapes(self):
        out = doc("repHtml", self.PARTS)
        sec = out[out.index("2. 종합 의견"):]
        self.assertIn('<h3>2. 종합 의견 <span class="tag pred">AI 작성</span></h3>', out)
        self.assertIn("&lt;b&gt;비산동&lt;/b&gt;은 &quot;예측&quot;이 길었습니다.", sec)
        self.assertNotIn("<b>", sec)
        self.assertNotIn("<mark", sec)  # AI 글에는 결론 표시(형광펜)를 하지 않는다
        self.assertIn('<h3>1. 요약</h3><ul class="pts"><li><mark class="hl on">', out)  # 다른 절은 그대로

    def test_copy_text_has_section(self):
        out = doc("repText", self.PARTS)
        self.assertIn('2. 종합 의견 (AI 작성)\n  - <b>비산동</b>은 "예측"이 길었습니다.\n  - ' + LINKS[1] + "\n", out)

    def test_notes_say_only_this_section_is_ai(self):
        new = notes({"content": {"links": LINKS}})
        self.assertIn("'종합 의견'을 뺀 집계 숫자와 문장은 모두 코드가 계산했습니다.", new)
        self.assertIn("'종합 의견'은 AI가 앞 절들의 내용을 서로 이어 정리한 글이며, 숫자를 쓰지 않습니다.", new)
        self.assertNotIn("집계 숫자와 문장은 모두 코드가 계산했습니다.", new)
        old = notes({"content": {"summary": ["예전 요약"], "changes": [], "now": []}})
        self.assertIn("집계 숫자와 문장은 모두 코드가 계산했습니다.", old)
        self.assertEqual([t for t in old if "종합 의견" in t], [])


class EffectsTest(unittest.TestCase):
    def test_effects_play_once_for_fresh_report(self):
        self.assertIn("CUR.fresh = S.rep;", HTML)
        self.assertIn("CUR.fresh = null; PLAY = { stop: false }; playDoc(", HTML)

    def test_reduced_motion_skips_typing(self):
        self.assertIn('if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;', HTML)


if __name__ == "__main__":
    unittest.main()

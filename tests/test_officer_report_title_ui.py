"""구청 화면(public.html) 현황 리포트 제목(2026-12-14 이찬영 요청, 화면 코드 확인).

- 제목을 적지 않으면 담당자가 고른 대상 기간과 대상 지역으로 정한다: 「서구·북구 하단 보고서 2026.12.8~2026.12.14」.
- 작성 전에 제목을 적을 수 있다(80자까지). 적은 제목은 서버에 같이 보내 stats.title 에 남는다.
- 발행된 현황 리포트는 작성한 담당자에게만 「제목 변경」이 보인다. 비우고 저장하면 자동 제목으로 돌아간다.
- 서버 쪽 규칙은 tests/test_report_title.py 가 확인한다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import re
import unittest
from pathlib import Path

from backend import report

PAGE = (Path(__file__).resolve().parents[1] / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")


class AutoTitleTest(unittest.TestCase):
    def test_auto_title_is_period_and_area(self):
        self.assertIn("const autoTitle = (span, area) => `${area || ALL_AREA} 보고서 ${span}`;", PAGE)
        self.assertIn('const ALL_AREA = "서구·북구 하단";', PAGE)
        self.assertEqual(report.ALL_AREA, "서구·북구 하단")  # 서버가 전체 범위에 붙이는 이름과 같다

    def test_saved_title_wins_and_weekly_keeps_its_title(self):
        self.assertIn(": (rep.stats || {}).title || autoTitle(repSpan(rep), (scopeOf(rep) || {}).label);", PAGE)
        self.assertIn('rep.kind === "weekly" ? (rep.content && rep.content.title) || `${weekLabel(rep)} 악취 주간 보고서`', PAGE)

    def test_period_text_is_shared(self):
        self.assertIn("const spanOf = (a, b) => a === b ? mdS(a) : `${mdS(a)}~${mdS(b)}`;", PAGE)
        self.assertIn("return r ? spanOf(r.start, r.end)", PAGE)
        self.assertIn("autoTitle(spanOf(S.from, S.to), rzArea())", PAGE)  # 작성 전 미리 보는 제목도 같은 모양

    def test_same_max_length_as_server(self):
        self.assertEqual(int(re.search(r"const TITLE_MAX = (\d+);", PAGE).group(1)), report.TITLE_MAX)


class TitleInputTest(unittest.TestCase):
    def test_title_input_before_writing(self):
        self.assertIn('<label class="rtitle" for="rTitle">리포트 제목</label><input id="rTitle"', PAGE)
        self.assertIn('placeholder="비워 두면 기간·지역으로 정해요"', PAGE)
        self.assertNotIn("비워 두면: ${escH(nextTitle())}", PAGE)  # 입력칸 밑 안내 문구는 뺐다(2026-12-15)

    def test_title_sent_with_report_and_cleared_after(self):
        self.assertIn("const title = cleanTitle(S.rTitle), tb = title ? { title } : {};", PAGE)
        self.assertIn('officerApi("/api/officer/reports", "POST", { start: from, end: to, ...body, ...tb,', PAGE)
        self.assertIn('S.rep = "making"; S.rTitle = ""; render();', PAGE)

    def test_typing_does_not_redraw(self):
        self.assertIn('if (e.target.id === "rTitle") S.rTitle = e.target.value;', PAGE)


class RetitleTest(unittest.TestCase):
    def test_only_author_sees_rename(self):
        self.assertIn('(rep && (rep.mine || rep.local) ? `<button class="btn ghost" data-act="retitle"', PAGE)

    def test_rename_calls_patch_and_blank_goes_back_to_auto(self):
        self.assertIn('officerApi(`/api/officer/reports/${encodeURIComponent(rid)}`, "PATCH", { title: title || null })', PAGE)
        self.assertIn('"제목을 바꿨어요." : "기간·지역으로 정한 제목으로 돌아갔어요."', PAGE)

    def test_failed_save_keeps_form_open(self):
        self.assertIn('err.textContent = "제목을 저장하지 못했어요. 잠시 뒤 다시 해 주세요."; err.hidden = false; return;', PAGE)

    def test_enter_saves_and_escape_cancels(self):
        self.assertIn('document.addEventListener("submit", e => { const f = e.target.closest("form.retitle"); if (f) { e.preventDefault(); saveTitle(f); } });', PAGE)
        self.assertIn('if (e.key === "Escape" && e.target.id === "titleEdit") { e.preventDefault(); closeRetitle(); }', PAGE)

    def test_form_survives_redraw(self):
        self.assertIn("if (S.retitle && sel && String(S.retitle.id) === String(sel.id)) openRetitle(sel, false); else S.retitle = null;", PAGE)

    def test_tab_only_report_renamed_in_this_tab(self):
        self.assertIn("sessionStorage.setItem(LOCAL_KEY, JSON.stringify(localReps().map(r => {", PAGE)


if __name__ == "__main__":
    unittest.main()

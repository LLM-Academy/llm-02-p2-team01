"""구청 화면(public.html) 리포트 탭: 범위 고르기와 삭제 단추의 약속(화면 코드 확인).

- 범위는 전체·서구·북구 하단 단추나 동 여러 개로 고르고, 서버에는 구(gu) 또는 동 번호(zones)로 보낸다.
- 삭제 단추는 직접 작성한 현황 리포트(서버가 준 mine)나 이 탭에만 있는 리포트에만 보이고, 확인 창을 거친다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")


class ScopeUiTest(unittest.TestCase):
    def test_scope_buttons_and_zone_boxes(self):
        self.assertIn('data-rgu="${k}"', PAGE)
        self.assertIn('[["all", "전체"], ...Object.entries(GU_W)]', PAGE)
        self.assertIn('const GU_W = { 서구: "서구", 북구: "북구 하단" };', PAGE)
        self.assertIn('<input type="checkbox" data-rz="${z.id}"', PAGE)
        self.assertNotIn("동을 하나도 고르지 않으면 전체예요.</p>", PAGE)  # 안내 문구는 뺐다(2026-12-15)
        self.assertIn('data-rzall="${v}"', PAGE)  # 구를 누르면 그 구의 동만, 전체 선택 칸과 함께

    def test_scope_is_sent_with_the_report_request(self):
        self.assertIn("rzAll() ? {} : rzGu() ? { gu: rzGu() } : { zones: S.rz.slice() }", PAGE)
        self.assertIn('officerApi("/api/officer/reports", "POST", { start: from, end: to, ...body,', PAGE)

    def test_report_shows_its_area(self):
        self.assertIn("<td>${escH(areaText(rep))}</td>", PAGE)
        self.assertIn("`대상 지역: ${areaText(rep)}`", PAGE)


class DeleteUiTest(unittest.TestCase):
    def test_delete_button_only_on_own_reports(self):
        self.assertIn('rep && (rep.mine || rep.local) ? `<button class="btn ghost" data-act="retitle" data-rid="${escH(rep.id)}">제목 변경</button><button class="btn danger" data-act="del"', PAGE)
        self.assertIn("${docBtns(rep)}", PAGE)

    def test_delete_goes_through_confirm_window(self):
        self.assertIn('<dialog class="confirm" id="delDlg"', PAGE)
        self.assertIn('data-dlg="cancel" autofocus>취소</button>', PAGE)  # 처음 초점은 취소
        self.assertIn("되돌릴 수 없어요", PAGE)
        self.assertIn('officerApi(`/api/officer/reports/${encodeURIComponent(rid)}`, "DELETE")', PAGE)


if __name__ == "__main__":
    unittest.main()

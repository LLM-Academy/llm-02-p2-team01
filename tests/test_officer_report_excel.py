"""구청 화면(public.html) 리포트: 글 복사·인쇄 말고도 엑셀로 복사하고 엑셀 파일로 내려받는다(화면 코드 확인).

- 엑셀 복사: 칸을 탭으로 나눈 글을 클립보드에 넣어, 엑셀에 붙이면 칸마다 나뉜다.
- 엑셀은 통계를 낼 수 있는 숫자 표만 담는다(글·문장 없음). 엑셀 파일은 누를 때만 SheetJS를 불러와 만든다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")


class ReportExcelTest(unittest.TestCase):
    def test_buttons_next_to_copy_and_print(self):
        self.assertIn('data-act="xcopy"', PAGE)
        self.assertIn('data-act="xlsx"', PAGE)

    def test_sheets_and_tab_separated_copy(self):
        self.assertIn("function repSheets(rep, view)", PAGE)
        for name in ['"동별 예측"', '"일자별 예측"', '"시간대별 예측"', '"향후 24시간"', '"제보 동별"', '"제보 처리"']:
            self.assertIn(f"name: {name}", PAGE)
        self.assertNotIn('name: "보고서"', PAGE)  # 글은 넣지 않고 통계용 숫자만
        self.assertIn('.join("\\t")', PAGE)

    def test_sheetjs_loaded_only_on_click_with_fixed_version(self):
        self.assertIn("xlsx@0.18.5/dist/xlsx.full.min.js", PAGE)
        self.assertNotIn('<script src="https://cdn.jsdelivr.net/npm/xlsx', PAGE)  # 처음부터 불러오지 않는다


if __name__ == "__main__":
    unittest.main()

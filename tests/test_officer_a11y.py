"""구청 화면(public.html) 웹 접근성 기본 점검.

웹 접근성 지침(KWCAG)에서 이 화면에 걸리는 기본 항목이 다시 빠지지 않게 본다.
탭 구조, 본문 바로가기, 키보드 자리 표시, 표 머리글, 키보드로 고를 수 있는 표 줄, 글자 대비(4.5:1).
"""
import re
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")
ROOT = re.search(r":root\s*\{(.*?)\}", PAGE, re.S).group(1)


def var(name):
    return re.search(rf"--{name}:\s*(#[0-9a-fA-F]{{6}})", ROOT).group(1)


def contrast(a, b):
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class TabsTest(unittest.TestCase):
    def test_tabs_follow_tab_pattern(self):
        self.assertIn('role="tablist"', PAGE)
        self.assertEqual(len(re.findall(r'<button role="tab" id="tab-\w+" data-view="\w+" aria-controls="panel" aria-label="[^"]+">', PAGE)), 3)  # 실시간 악취 현황 · 의심 구역 · 리포트(악취 예보 전망 탭은 없앴다)
        self.assertIn('<div id="panel" role="tabpanel"', PAGE)
        self.assertIn('setAttribute("aria-selected"', PAGE)  # 고른 탭 표시
        self.assertIn("ArrowRight", PAGE)  # 탭끼리 화살표로 옮기기

    def test_skip_link_goes_to_panel(self):
        self.assertIn('<a class="skip" href="#panel">본문 바로가기</a>', PAGE)

    def test_keyboard_focus_is_visible(self):
        self.assertIn(":focus-visible {", PAGE)


class TableTest(unittest.TestCase):
    def test_every_header_cell_has_scope(self):
        self.assertEqual(re.findall(r"<th(?![^>]*\bscope=)[ >]", PAGE), [])

    def test_clickable_rows_can_be_chosen_by_keyboard(self):
        rows = [ln for ln in PAGE.splitlines() if '<tr class="row' in ln]
        self.assertGreaterEqual(len(rows), 2)
        for ln in rows:
            self.assertIn('class="rowbtn"', ln)


class ContrastTest(unittest.TestCase):
    def test_text_colors_meet_4_5_to_1(self):
        white, soft, bg = "#ffffff", var("accent-soft"), var("bg")
        for name in ("sub", "up", "down", "accent", "ink"):
            for back in (white, soft, bg):
                self.assertGreaterEqual(contrast(var(name), back), 4.5, f"--{name} on {back}")
        for back in (white, bg):  # --faint 는 흰 바탕·회색 바탕 위 보조 글자에만 쓴다
            self.assertGreaterEqual(contrast(var("faint"), back), 4.5, f"--faint on {back}")

    def test_faint_is_not_used_on_selected_rows(self):
        self.assertNotIn("td:first-child small { font-weight: 400; color: var(--faint)", PAGE)


if __name__ == "__main__":
    unittest.main()

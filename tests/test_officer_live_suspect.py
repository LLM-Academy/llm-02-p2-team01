"""구청 화면: 실시간 악취 현황 → 의심 구역(역추적) 잇기(2026-12-14 이찬영 요청·확인, 화면 코드 확인).

- 두 탭은 같은 기준 시각(base())과 같은 동(S.zone)을 보는 한 흐름이라 탭 줄에서 한 테두리로 묶고 사이를 세로줄(|)로 나눈다(› 화살표는 빼기로 함, 2026-12-14 이찬영 요청).
  구청 화면(public.html)과 시뮬레이션(public-sim.html)의 탭 줄이 같다.
- 실시간 악취 현황의 동 설명 칸에 「의심 구역에서 역추적 보기 ›」를 둔다. 누르면 의심 구역 탭이 같은 동으로 열린다.
  악취 예보 전망(앞으로 시각)에는 두지 않는다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")
SIM = (ROOT / "prototype" / "screens" / "public-sim.html").read_text(encoding="utf-8")


class TabGroupTest(unittest.TestCase):
    def test_live_and_suspect_tabs_in_one_group(self):
        g = re.search(r'<span class="tgroup" role="none">(.*?)</span>\n', PAGE).group(1)
        self.assertEqual(re.findall(r'id="(tab-\w+)"', g), ["tab-live", "tab-suspect"])
        self.assertIn('<span class="tsep" aria-hidden="true"></span>', g)  # 세로줄은 그림이라 화면 읽기 프로그램이 읽지 않는다
        self.assertNotIn("›", g)

    def test_simulation_tab_row_groups_the_same(self):
        g = re.search(r'<span class="tgroup">(.*?)</span>\n', SIM).group(1)
        self.assertEqual(re.findall(r'href="/screens/public.html\?view=(\w+)"', g), ["live", "suspect"])

    def test_group_style_in_both_pages(self):
        for page in (PAGE, SIM):
            self.assertIn(".tabnav .tgroup { display: flex; align-items: center;", page)
            self.assertIn(".tabnav .tsep { flex: none; width: 1px; height: 16px;", page)  # 넓은 화면: 세로줄
            self.assertIn(".tabnav .tsep { display: none; }", page)  # 좁은 화면 메뉴는 세로줄 없이 한 테두리로

    def test_arrow_keys_still_walk_all_tabs(self):
        self.assertIn('[...$("tabs").querySelectorAll("[role=tab]")]', PAGE)  # 묶음 안의 탭도 차례대로 돈다


class TraceLinkTest(unittest.TestCase):
    def test_link_only_on_live_tab(self):
        # 냄새가 닿는(2단계 이상) 동에만 둔다(2026-12-15 이찬영 결정, tests/test_officer_trace.py)
        self.assertIn('(S.view === "live" ? (traceable(z.id) ? `<button type="button" class="go" data-view="suspect" data-trace>의심 구역에서 역추적 보기 ›</button>`', PAGE)

    def test_link_goes_to_top_and_focuses_suspect_tab(self):
        self.assertIn('if (d.trace != null) { scrollTo({ top: 0 }); $("tab-suspect").focus({ preventScroll: true }); }', PAGE)

    def test_both_tabs_share_time_and_zone(self):
        self.assertIn("const b = base(), cur = b.cols[b.i], t = cur.t, zs = traceZones(t), all = S.sAll, z = all ? null : D.zones.find(q => q.id === S.zone);", PAGE)  # 의심 구역(전체면 동 없음)
        self.assertIn("function renderSituation() {\n  const b = base()", PAGE)  # 실시간 악취 현황


if __name__ == "__main__":
    unittest.main()

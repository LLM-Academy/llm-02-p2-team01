"""구청 화면(public.html) 칸 배치: 실시간 악취 현황·악취 예보 전망은 3D 지도를 제목 바로 밑, 맨 앞에 둔다(화면 코드의 약속 확인).

- 실시간 악취 현황·악취 예보 전망: 제목 → 3D 지도(넓게) → 요약 칸 → 본문·동 설명 (2026-12-14 이찬영 확인)
- 의심 구역·리포트: 지도를 숨기고, 리포트에 넣을 지도 그림을 받을 때만 화면 밖에서 편다
- 지도(iframe)는 탭을 바꿔도 옮기지 않고 CSS 자리만 바꾼다. 옮기면 지도가 다시 열린다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")


class MapFirstLayoutTest(unittest.TestCase):
    def test_live_and_hourly_tabs_put_map_first(self):
        self.assertIn('.grid.mapfirst { grid-template-areas: "map map" "kpis kpis" "main side";', PAGE)  # 넓은 화면
        self.assertIn('.grid.mapfirst { grid-template-areas: "map" "kpis" "main" "side"; }', PAGE)  # 좁은 화면
        self.assertIn('$("grid").classList.toggle("mapfirst", ["live", "hourly"].includes(S.view));', PAGE)

    def test_map_card_sits_in_grid_outside_side_column(self):
        grid = PAGE.index('<div class="grid" id="grid">')
        self.assertLess(PAGE.index('id="mapCard"', grid), PAGE.index('id="kpis"', grid))
        side = PAGE.index('<aside class="side">', grid)
        self.assertNotIn("<iframe", PAGE[side:PAGE.index("</aside>", side)])


class OtherTabsLayoutTest(unittest.TestCase):
    def test_wide_tabs_hide_map_but_report_snapshot_can_open_it(self):
        self.assertIn(".grid.full .side, .grid.full > .mapcard, .grid.full > .kpis { display: none; }", PAGE)
        self.assertIn(".grid.full.snap > .mapcard { display: block;", PAGE)


if __name__ == "__main__":
    unittest.main()

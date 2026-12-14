"""구청 화면(public.html) 칸 배치: 실시간 악취 현황·악취 예보 전망은 3D 지도를 제목 바로 밑, 맨 앞에 둔다(화면 코드의 약속 확인).

- 실시간 악취 현황·악취 예보 전망: 제목 → 3D 지도(넓게) → 요약 칸 → 본문·동 설명 (2026-12-14 이찬영 확인)
- 넓은 화면에서는 지도가 가로 3/4, 요약 칸이 1/4에 세로로 쌓이고 두 칸 높이를 맞춘다 (2026-12-14 이찬영 확인)
- 모든 탭의 지도는 오른쪽에 둔다: 지도 탭의 3D 지도, 의심 구역의 역추적 지도, 리포트 요약의 지도 그림, 시뮬레이션의 확산 지도.
  좁은 화면(1100px 이하)은 한 줄로 쌓고 지도를 먼저 둔다 (2026-12-14 이찬영 요청)
- 의심 구역·리포트: 지도를 숨기고, 리포트에 넣을 지도 그림을 받을 때만 화면 밖에서 편다
- 지도(iframe)는 탭을 바꿔도 옮기지 않고 CSS 자리만 바꾼다. 옮기면 지도가 다시 열린다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")


class MapFirstLayoutTest(unittest.TestCase):
    def test_live_and_hourly_tabs_put_map_first(self):
        self.assertIn('.grid.mapfirst { grid-template-columns: minmax(0, 1fr) minmax(0, 3fr); grid-template-areas: "kpis map" "side main";', PAGE)  # 넓은 화면: 지도는 오른쪽
        self.assertIn('.grid.mapfirst { grid-template-columns: minmax(0, 1fr); grid-template-areas: "map" "kpis" "main" "side"; }', PAGE)  # 좁은 화면
        self.assertIn('$("grid").classList.toggle("mapfirst", ["live", "hourly"].includes(S.view));', PAGE)

    def test_wide_screen_stacks_summary_cards_beside_map(self):
        wide = PAGE[:PAGE.index("@media (max-width: 1100px)")]
        self.assertIn(".grid.mapfirst > .kpis { align-self: stretch; grid-template-columns: minmax(0, 1fr); grid-auto-rows: 1fr; }", wide)  # 한 줄에 하나씩, 같은 높이
        self.assertIn(".grid.mapfirst > .mapcard { align-self: stretch; display: flex; flex-direction: column; }", wide)
        self.assertIn(".grid.mapfirst > .mapcard iframe { flex: 1;", wide)  # 요약 칸이 더 길면 지도가 같이 길어진다
        narrow = PAGE[PAGE.index("@media (max-width: 1100px)"):]
        self.assertIn(".grid.mapfirst > .kpis { grid-template-columns: repeat(2, 1fr); grid-auto-rows: auto; }", narrow)  # 좁은 화면은 전처럼 두 칸씩

    def test_map_card_sits_in_grid_outside_side_column(self):
        grid = PAGE.index('<div class="grid" id="grid">')
        self.assertLess(PAGE.index('id="mapCard"', grid), PAGE.index('id="kpis"', grid))
        side = PAGE.index('<aside class="side">', grid)
        self.assertNotIn("<iframe", PAGE[side:PAGE.index("</aside>", side)])


class MapOnRightTest(unittest.TestCase):
    SIM = (Path(__file__).resolve().parents[1] / "prototype" / "screens" / "public-sim.html").read_text(encoding="utf-8")

    def test_suspect_map_column_on_right(self):
        wide = PAGE[:PAGE.index("@media (max-width: 1100px)")]
        self.assertIn(".sgrid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.35fr);", wide)
        self.assertIn(".sgrid > .mapcol { order: 2; }", wide)
        self.assertIn('<div class="sgrid"><div class="scol mapcol"><section class="card"><div class="cardhead"><h2>역추적 의심 구역', PAGE)  # 산업단지 칸도 같은 칸에

    def test_report_summary_map_on_right(self):
        wide = PAGE[:PAGE.index("@media (max-width: 1100px)")]
        self.assertIn(".sumrow { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.1fr);", wide)
        self.assertIn(".sumrow figure { margin: 0; order: 2; }", wide)

    def test_narrow_screen_puts_map_first(self):
        narrow = PAGE[PAGE.index("@media (max-width: 1100px)"):]
        self.assertIn(".sgrid > .mapcol, .sumrow figure { order: 0; }", narrow)

    def test_simulation_map_on_right(self):
        self.assertIn(".grid2.wide { grid-template-columns: minmax(0, 1fr) minmax(0, 620px); }", self.SIM)
        self.assertIn(".grid2.wide > .mapcol { order: 2; }", self.SIM)
        self.assertIn(".grid2.wide > .mapcol { order: 0; }", self.SIM[self.SIM.index("@media (max-width: 1100px)"):])
        self.assertIn('<section class="card mapcol">\n      <div class="h2row"><h2>냄새가 퍼지는 모양', self.SIM)


class OtherTabsLayoutTest(unittest.TestCase):
    def test_wide_tabs_hide_map_but_report_snapshot_can_open_it(self):
        self.assertIn(".grid.full .side, .grid.full > .mapcard, .grid.full > .kpis { display: none; }", PAGE)
        self.assertIn(".grid.full.snap > .mapcard { display: block;", PAGE)


if __name__ == "__main__":
    unittest.main()

"""구청 화면(public.html) 칸 배치: 실시간 악취 현황·악취 예보 전망은 요약 칸 띠와 3D 지도를 맨 앞에 둔다(화면 코드의 약속 확인).

- 실시간 악취 현황·악취 예보 전망: 제목 → 요약 칸(가로 한 줄 띠) → 왼쪽 본문·동 설명, 오른쪽 3D 지도 (2026-12-15 윤가언 요청)
- 요약 칸 띠는 칸 수만큼 같은 너비로 나누고 칸 사이에 세로줄을 둔다. 좁은 화면은 지도 아래에 두 칸씩 둔다 (2026-12-15 윤가언 요청)
- 모든 탭의 지도는 오른쪽에 둔다: 지도 탭의 3D 지도, 의심 구역의 역추적 지도, 리포트 요약의 지도 그림.
  좁은 화면(1100px 이하)은 한 줄로 쌓고 지도를 먼저 둔다 (2026-12-14 이찬영 요청)
- 시뮬레이션은 바꾸기 전 지도를 왼쪽, 바꾼 뒤 지도를 오른쪽에 나란히 둔다 (2026-12-15 이찬영 요청)
- 의심 구역·리포트: 지도를 숨기고, 리포트에 넣을 지도 그림을 받을 때만 화면 밖에서 편다
- 지도(iframe)는 탭을 바꿔도 옮기지 않고 CSS 자리만 바꾼다. 옮기면 지도가 다시 열린다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")


class MapFirstLayoutTest(unittest.TestCase):
    def test_live_and_hourly_tabs_put_map_first(self):
        self.assertIn('.grid.mapfirst { grid-template-columns: minmax(0, 2fr) minmax(0, 3fr); grid-template-areas: "kpis kpis" "main map" "side map";', PAGE)  # 넓은 화면: 요약 칸 띠 아래 왼쪽 표, 오른쪽 지도
        self.assertIn('.grid.mapfirst { grid-template-columns: minmax(0, 1fr); grid-template-areas: "map" "kpis" "main" "side"; }', PAGE)  # 좁은 화면
        self.assertIn('$("grid").classList.toggle("mapfirst", ["live", "hourly"].includes(S.view));', PAGE)

    def test_wide_screen_puts_summary_strip_above_map(self):
        wide = PAGE[:PAGE.index("@media (max-width: 1100px)")]
        self.assertIn(".grid.mapfirst > .kpis { grid-template-columns: none; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); }", wide)  # 가로 한 줄, 칸 수만큼 같은 너비
        self.assertIn("#kpis { gap: 1px; background: var(--line);", wide)  # 칸 사이 세로줄
        self.assertIn(".grid.mapfirst > .mapcard { align-self: start; position: sticky; top: 76px; }", wide)  # 표를 내려 봐도 지도가 따라온다
        narrow = PAGE[PAGE.index("@media (max-width: 1100px)"):]
        self.assertIn(".grid.mapfirst > .kpis { grid-template-columns: repeat(2, 1fr); grid-auto-flow: row; }", narrow)  # 좁은 화면은 전처럼 두 칸씩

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

    def test_simulation_before_on_left_after_on_right(self):
        """시뮬레이션은 바꾸기 전 지도(왼쪽)와 바꾼 뒤 지도(오른쪽)를 같은 너비로 나란히 둔다. 좁은 화면은 한 줄로 쌓는다."""
        self.assertIn(".cmp { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);", self.SIM)
        self.assertLess(self.SIM.index('id="map_before"'), self.SIM.index('id="map_after"'))
        self.assertIn("@media (max-width: 1100px) { .cmp, .ctlrow { grid-template-columns: 1fr; } }", self.SIM)


class OtherTabsLayoutTest(unittest.TestCase):
    def test_wide_tabs_hide_map_but_report_snapshot_can_open_it(self):
        self.assertIn(".grid.full .side, .grid.full > .mapcard, .grid.full > .kpis { display: none; }", PAGE)
        self.assertIn(".grid.full.snap > .mapcard { display: block;", PAGE)


if __name__ == "__main__":
    unittest.main()


class LiveFitsOneScreenTest(unittest.TestCase):
    """실시간 악취 현황은 넓은 화면에서 스크롤 없이 한 화면에 들어오고, 동을 누르면 동 상세 화면으로 간다 (2026-12-15 윤가언 요청)"""

    def test_live_tab_fits_viewport_on_wide_screen(self):
        self.assertIn('document.body.classList.toggle("fit", S.view === "live");', PAGE)
        self.assertIn("body.fit main { height: calc(100dvh - 60px);", PAGE)
        self.assertIn("body.fit .grid > #mainCard { align-self: stretch; overflow: auto; min-height: 0; }", PAGE)  # 표는 칸 안에서만 내려 본다
        self.assertIn("body.fit .grid > .side, body.fit .mapcard > .cardhead { display: none; }", PAGE)  # 동 설명은 동 상세 화면으로 옮겼다

    def test_zone_row_opens_detail_screen(self):
        self.assertIn('else if (d.z && S.view === "live") { location.href = `/screens/address_detail.html?zone=${encodeURIComponent(d.z)}`; return; }', PAGE)
        detail = (Path(__file__).resolve().parents[1] / "prototype" / "screens" / "address_detail.html").read_text(encoding="utf-8")
        self.assertIn('<html lang="ko" class="locked">', detail)  # 담당자 확인 전에는 보이지 않는다
        self.assertIn('fetch("/api/officer/me"', detail)  # 의심 후보는 구청 담당자에게만
        self.assertIn('href="/screens/public.html?view=suspect&zone=${encodeURIComponent(Z.id)}"', detail)
        self.assertIn('if (D.zones.some(q => q.id === z)) S.zone = z;', PAGE)  # 역추적 보기로 돌아오면 같은 동

"""구청 화면(public.html) 칸 배치: 실시간 악취 현황은 요약 칸 띠와 3D 지도를 맨 앞에 둔다(화면 코드의 약속 확인).

- 실시간 악취 현황: 제목 → 요약 칸(가로 한 줄 띠) → 왼쪽 본문·동 설명, 오른쪽 3D 지도 (2026-12-15 윤가언 요청)
- 요약 칸 띠는 칸 수만큼 같은 너비로 나누고 칸 사이에 세로줄을 둔다. 좁은 화면은 지도 아래에 두 칸씩 둔다 (2026-12-15 윤가언 요청)
- 모든 탭의 지도는 오른쪽에 둔다: 지도 탭의 3D 지도, 의심 구역의 역추적 지도(화면 높이를 다 쓴다), 리포트 요약의 지도 그림.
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
        self.assertIn('.grid.mapfirst { grid-template-columns: minmax(0, 2fr) minmax(0, 3fr); grid-template-areas: "kpis kpis" "main map" "acc map" "side map";', PAGE)  # 넓은 화면: 요약 칸 띠 아래 왼쪽 표, 오른쪽 지도
        self.assertIn('.grid.mapfirst { grid-template-columns: minmax(0, 1fr); grid-template-areas: "map" "kpis" "main" "acc" "side"; }', PAGE)  # 좁은 화면
        self.assertIn('$("grid").classList.toggle("mapfirst", S.view === "live");', PAGE)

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
        self.assertIn(".susgrid { display: grid; grid-template-columns: minmax(0, 1.36fr) minmax(360px, 1fr);", wide)  # 왼쪽 카드, 오른쪽 지도
        self.assertIn(".smapbox { position: sticky; top: 76px; height: calc(100dvh - 96px);", wide)  # 카드를 내려 봐도 지도가 화면 높이로 따라온다
        i = PAGE.index('$("mainCard").innerHTML = `<div class="susgrid"><div class="suscol">')
        self.assertLess(i, PAGE.index('<section class="smapbox" id="smapBox" aria-label="역추적 지도">', i))  # 지도 칸은 카드 칸 뒤(오른쪽)

    def test_report_summary_map_on_right(self):
        wide = PAGE[:PAGE.index("@media (max-width: 1100px)")]
        self.assertIn(".sumrow { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.1fr);", wide)
        self.assertIn(".sumrow figure { margin: 0; order: 2; }", wide)

    def test_narrow_screen_puts_map_first(self):
        narrow = PAGE[PAGE.index("@media (max-width: 1100px)"):]
        self.assertIn(".sumrow figure { order: 0; }", narrow)
        self.assertIn(".susgrid > .smapbox { order: -1;", narrow)  # 의심 구역도 지도부터

    def test_simulation_before_on_left_after_on_right(self):
        """시뮬레이션은 바꾸기 전 지도(왼쪽)와 바꾼 뒤 지도(오른쪽)를 같은 너비로 나란히 둔다. 좁은 화면은 한 줄로 쌓는다."""
        self.assertIn(".mapstack { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 12px; }", self.SIM)
        self.assertLess(self.SIM.index('id="map_before"'), self.SIM.index('id="map_after"'))
        self.assertIn("@media (max-width: 1100px) { .mapstack { grid-template-columns: minmax(0, 1fr); } }", self.SIM)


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
        self.assertIn('if (D.zones.some(q => q.id === z)) { S.zone = z; S.sAll = false; }', PAGE)  # 역추적 보기로 돌아오면 같은 동(대상 동 전체가 아니라)

    def test_detail_screen_looks_like_live_tab(self):
        """동 상세는 실시간 악취 현황과 같은 모양이다: 요약 칸 띠, 시간별 예측 그래프, 냄새가 온 쪽, 그 동을 비추는 3D 지도. 넓은 화면은 스크롤 없이 한 화면 (2026-12-15 윤가언 요청)"""
        detail = (Path(__file__).resolve().parents[1] / "prototype" / "screens" / "address_detail.html").read_text(encoding="utf-8")
        # 요약 칸은 현재 · 1시간 뒤 · 6시간 후 예측의 단계다(바람 칸과 「유지」 같은 말은 두지 않는다)
        self.assertIn('kpi(isNow ? "현재" : "그 시각", lvv(l), "now") + kpi("1시간 뒤", ls.length ? lvv(ls[0]) : none, "fut") + kpi(`${NEAR}시간 후 예측`, peak ? lvv(peak) : none, "fut");', detail)
        self.assertIn(".kpis { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 1fr) minmax(0, 1fr);", detail)  # 현재 칸은 넓게, 예측 칸은 옅고 작게 해서 구별한다
        self.assertIn(".col { grid-template-rows: auto 1fr; overflow: auto; min-height: 0; }", detail)  # 악취 원인 추정 칸이 지도와 같은 곳에서 끝난다
        self.assertIn('<span class="r"><span class="now">${tip}</span></span></div>` + chart(t, isNow, l, fut, ls, tip);', detail)  # 현재 값은 그래프 칸 오른쪽 위에 고정
        self.assertIn("<h2>악취 원인 추정</h2>", detail)
        self.assertNotIn('class="tag', detail)  # 제목 옆 「예측」 표시는 두지 않는다
        index = (Path(__file__).resolve().parents[1] / "prototype" / "index.css").read_text(encoding="utf-8")
        self.assertIn("body.embed.compact .wxCard { display: none !important; } body.embed.compact .wxBtn { pointer-events: none; }", index)  # 작은 칸 지도에서는 바람 창이 열리지 않는다
        self.assertIn('PASTFC = Object.fromEntries(zs.map(z => [z.zone_id, byHour(z.past)]));', detail)  # 지난 시간은 서버가 그때 낸 예보. 지어내지 않는다
        self.assertIn("main { height: 100dvh; padding-bottom: 20px; grid-template-rows: auto auto auto minmax(0, 1fr); }", detail)
        self.assertIn("iframe { flex: 1; height: auto; min-height: 0; }", detail)  # 지도가 남은 높이를 쓴다
        self.assertIn('<iframe id="map" src="/?embed=1&amp;officer=1"', detail)  # 구청 지도(제보 반영 전 단계)
        self.assertIn('zone: Z.id, focus: true, compact: true, wx: true }', detail)  # 그 동을 가운데로, 바람 카드는 보이게
        self.assertIn("const lvOf = (t, zid) =>", detail)  # 단계는 public.html 과 같은 서버 예보·확산 값, 새로 만들지 않는다

"""구청 화면(screens/public.html)에 끼운 3D 지도가 주민 제보를 그리지 않고, 작은 칸 모드로 열리는지 본다(화면 코드의 약속 확인).

AGENTS.md: 구청 화면과 구청 리포트에는 주민 제보를 넣지 않는다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "prototype"
MAP = (ROOT / "index.html").read_text(encoding="utf-8")
OFFICER = (ROOT / "screens" / "public.html").read_text(encoding="utf-8")


class OfficerMapTest(unittest.TestCase):
    def test_officer_screen_opens_officer_map(self):
        self.assertIn('src="/?embed=1&amp;officer=1"', OFFICER)

    def test_officer_screen_asks_for_compact_map(self):
        self.assertIn('type: "sumgil-view", view, idx, zone: S.zone, compact: true', OFFICER)
        # 나침반·바람 카드는 구청 지도에도 보인다(지도 각도가 달라도 바람 방향을 알 수 있게, 2026-12-15 윤가언 요청)
        self.assertIn("compact: true, wx: true }", OFFICER)
        self.assertIn("body.embed.compact:not(.wxon) .wx { display: none; }", (Path(__file__).resolve().parents[1] / "prototype" / "index.html").read_text(encoding="utf-8"))

    def test_officer_flag_needs_embed(self):
        self.assertIn('const IS_OFFICER = IS_EMBED && new URLSearchParams(location.search).has("officer");', MAP)

    def test_no_reflected_zones_on_officer_map(self):
        # "제보 반영" 표시와 제보 자리 칸 올리기는 모두 reflectedZones()를 거친다
        self.assertIn("const reflectedZones = () => { try { return !IS_OFFICER &&", MAP)

    def test_officer_map_uses_forecast_before_reports(self):
        self.assertIn("IS_OFFICER ? h.base_risk : h.risk", MAP)

    def test_officer_map_drops_report_spots(self):
        self.assertIn("const rs = IS_OFFICER ? {} : d.report_spots || {};", MAP)
        self.assertNotIn("SPOT_LL = d.report_spots", MAP)


if __name__ == "__main__":
    unittest.main()

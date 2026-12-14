"""구청 실시간 악취 현황: 요약 칸을 누르면 그 칸이 말하는 동들을 3D 지도에서 동별 단계 색으로 깜빡인다(2026-12-14 이찬영 요청).

- 구청 화면(prototype/screens/public.html)은 동 id 와 단계만 보낸다({type:"sumgil-zones", zones:[{id, lv}], blink}).
- 지도(prototype/index.html, ?embed)는 받은 단계 그대로 단계 색(lvColor)으로 칠한다. 값을 새로 만들지 않는다.
- 동이 없는 칸(0곳)은 단추가 아니다. 1단계는 칠하지 않는다. 다른 탭으로 가면 걷는다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = (ROOT / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")
MAP = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")


class OfficerSideTest(unittest.TestCase):
    def test_cards_with_zones_are_buttons(self):
        self.assertIn("const kpiPick = (k, zs, h, tag, b, s) => !zs.length ? kpi(h, tag, b, s) :", PUBLIC)  # 0곳이면 그냥 칸
        self.assertIn('<button type="button" class="kpi" data-k="${k}" aria-pressed="${S.kpi === k}"', PUBLIC)
        for k in range(4):
            self.assertIn(f"kpiPick({k}, KZ[{k}],", PUBLIC)

    def test_card_zones_and_colors(self):
        # 지금 칸은 지금 단계, 앞으로 칸은 오를 최고 단계로 칠한다. 최고 단계 칸은 카드에 적힌 그 동 하나다
        self.assertIn("KZ = [high.map(r => [r.z.id, r.l]), mid.map(r => [r.z.id, r.l]), rising.map(r => [r.z.id, r.peak]), "
                      "top && top.peak >= 2 ? [[top.z.id, top.peak]] : []];", PUBLIC)

    def test_sends_only_ids_and_levels(self):
        self.assertIn('postMessage({ type: "sumgil-zones", zones: zs.map(([id, lv]) => ({ id, lv })), blink }, location.origin)', PUBLIC)
        self.assertIn("sendZones(true);", PUBLIC)  # 누를 때만 깜빡이고 카메라를 옮긴다
        self.assertIn("  syncMap();\n  sendZones(false);\n}", PUBLIC)  # 다시 그릴 때는 색만 고친다

    def test_cleared_outside_live_tab(self):
        self.assertIn('if (S.view !== "live") S.kpi = null;', PUBLIC)
        self.assertIn('const zs = S.view === "live" && S.kpi != null ? KZ[S.kpi] || [] : [];', PUBLIC)

    def test_hourly_cards_stay_plain(self):
        hourly = PUBLIC[PUBLIC.index("function renderHourly"):]
        hourly = hourly[:hourly.index("\nfunction ", 10)]
        self.assertNotIn("kpiPick(", hourly)


class MapSideTest(unittest.TestCase):
    def setUp(self):
        i = MAP.index('e.data.type !== "sumgil-zones"')
        self.block = MAP[i:MAP.index("\n  });", i)]

    def test_paints_with_level_color_from_message(self):
        self.assertIn("new THREE.Color(lvColor(lv))", self.block)
        self.assertIn("q.lv >= 1 && q.lv <= 5", self.block)
        self.assertNotIn("zoneLevels", self.block)  # 단계를 새로 계산하지 않는다

    def test_blinks_then_stays_and_respects_reduced_motion(self):
        self.assertIn('matchMedia("(prefers-reduced-motion: reduce)").matches', self.block)
        self.assertIn("if (n >= 8) { clearInterval(zoneTimer);", self.block)
        self.assertIn("fitPts(pts, true)", self.block)  # 동들이 모두 보이게 카메라를 옮긴다

    def test_only_inside_embed(self):
        start = MAP.rindex("if (EMBED) {", 0, MAP.index('e.data.type !== "sumgil-zones"'))
        self.assertGreater(start, 0)
        self.assertTrue(re.search(r"zoneObj\.forEach\(m => \{ scene\.remove\(m\);", self.block))


if __name__ == "__main__":
    unittest.main()

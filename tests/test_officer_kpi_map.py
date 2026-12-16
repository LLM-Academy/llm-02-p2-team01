"""구청 실시간 악취 현황: 요약 칸을 누르면 그 칸이 말하는 동들을 3D 지도에서 동별 단계 색으로 깜빡인다(2026-12-14 이찬영 요청).

- 구청 화면(prototype/screens/public.html)은 동 id 와 단계만 보낸다({type:"sumgil-zones", zones:[{id, lv}], blink}).
- 지도(prototype/index.html, ?embed)는 받은 단계 그대로 단계 색(lvColor)으로 칠한다. 값을 새로 만들지 않는다.
- 동이 없는 칸(0곳)은 단추가 아니다. 1단계 칸도 누르면 칠한다(2026-12-15 윤가언 요청). 다른 탭으로 가면 걷는다.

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
        # 현재 1~5단계 칸: 범례와 같은 단계 채움 색의 숫자·말과 곳 수만 적는다. 동 이름과 안내 글은 두지 않는다
        self.assertIn('byLv.map((rs, k) => kpiPick(k, KZ[k], `<span class="klv" style="color:var(--l${k + 1})"><i>${k + 1}</i>${WORD[k + 1]}</span>`, TAG.pred, `${rs.length}곳`, ""))', PUBLIC)
        self.assertNotIn("지도에서 보기", PUBLIC)

    def test_card_zones_and_colors(self):
        # 칸마다 그 단계인 동을 지금 단계로 칠한다. 1단계 칸도 칠한다
        self.assertIn("const byLv = [1, 2, 3, 4, 5].map(l => s.rows.filter(r => r.l === l));", PUBLIC)
        self.assertIn("KZ = byLv.map(rs => rs.map(r => [r.z.id, r.l]));", PUBLIC)
        self.assertNotIn("r.peakAt.head})</span>` : '<span class=\"dash\">—", PUBLIC)  # 6시간 후 예측 칸에 시각을 적지 않는다

    def test_live_table_and_legend(self):
        # 표의 현재·6시간 후 예측은 단계 색 바탕에 단계 말만, 범례는 이어 붙인 색 띠이고 설명 글은 두지 않는다(2026-12-15 윤가언 요청)
        self.assertIn('const chipW = l => `<i class="lv w l${l}">${WORD[l]}</i>`;', PUBLIC)
        self.assertIn('<th scope="col">${isNow ? "현재" : "그 시각"}</th><th scope="col">1시간 후</th>', PUBLIC)
        self.assertIn("${S.all ? \"접기\" : \"전체 보기\"}</button>` : \"\") + legend();", PUBLIC)
        self.assertIn('["북구", "북구"]].map(([k, w]) => `<button data-gu=', PUBLIC)
        self.assertIn("table.live .lv.w { min-width: 0; width: 100%; max-width: 100px; padding: 0 4px; }", PUBLIC)  # 단계 칸 너비를 맞추되 좁은 칸에서는 줄어든다(가로 스크롤 없이)
        self.assertIn('aria-pressed="${r.z.id === S.zone}">${r.z.name}</button></td><td>${chipW(r.l)}</td>', PUBLIC)  # 동 이름 옆 작은 글(구·센서)은 두지 않는다

    def test_left_menu_shared_by_three_screens(self):
        # 넓은 화면은 헤더를 왼쪽 남색 메뉴로 세운다. 세 화면이 /officer.css 를 <style> 뒤에 부른다(2026-12-15 윤가언 요청)
        css = (ROOT / "prototype" / "officer.css").read_text(encoding="utf-8")
        self.assertIn("@media screen and (min-width: 1025px)", css)
        self.assertIn(".top { position: fixed; left: 0; top: 0; bottom: 0; width: 220px;", css)
        for f in ("public.html", "public-sim.html", "address_detail.html"):
            page = (ROOT / "prototype" / "screens" / f).read_text(encoding="utf-8")
            self.assertIn('</style>\n<link rel="stylesheet" href="/officer.css">', page)

    def test_sends_only_ids_and_levels(self):
        self.assertIn('postMessage({ type: "sumgil-zones", zones: zs.map(([id, lv]) => ({ id, lv })), blink, ...(edge ? { edge } : {}) }, location.origin)', PUBLIC)
        self.assertIn("sendZones(true);", PUBLIC)  # 누를 때만 깜빡이고 카메라를 옮긴다
        self.assertIn("  syncMap();\n  sendZones(false);\n}", PUBLIC)  # 다시 그릴 때는 색만 고친다

    def test_cleared_outside_live_tab(self):
        self.assertIn('if (S.view !== "live") S.kpi = null;', PUBLIC)
        self.assertIn('const zs = S.view === "live" && S.kpi != null ? KZ[S.kpi] || [] : [];', PUBLIC)

    def test_forecast_tab_is_gone(self):
        # 악취 예보 전망 탭과 그 내용은 없앴다(2026-12-15 윤가언 요청). 예보는 실시간 악취 현황의 「6시간 후 예측」·「1시간 뒤」와 동 상세에서 본다
        for page in ("public.html", "public-sim.html", "address_detail.html"):
            text = (ROOT / "prototype" / "screens" / page).read_text(encoding="utf-8")
            self.assertNotIn("악취 예보 전망", text)
            self.assertNotIn("view=hourly", text)
        self.assertNotIn("renderHourly", PUBLIC)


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

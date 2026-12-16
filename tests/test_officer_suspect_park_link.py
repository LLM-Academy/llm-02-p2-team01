"""구청 화면 의심 구역 탭: 「의심되는 산업단지」(예전 「냄새가 온 산업단지」) ↔ 「의심 후보 목록」 잇기(2026-12-14 이찬영 요청, 화면 코드 확인).

- 두 칸은 같은 예측 냄새 몫(backend/suspects.json)을 쓴다. 후보(점)가 든 산단을 c.park 로 적어 두 칸을 잇는다.
- 후보를 고르면 산단 칸이 그 산단으로, 산단을 고르면 그 안의 첫 후보로 같이 바뀐다.
- 산단 안에 후보가 없으면 까닭(예측 몫이 후보 3곳보다 작음 · 산단 전체에 고르게 둔 배출원 · 이 시각 냄새에 닿지 않음)을 적는다.
- 후보가 든 산단은 그 후보의 몫이 산단 몫에 들어가 산단 칸에서 빠지지 않는다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")


class ParkOfCandidateTest(unittest.TestCase):
    def test_each_candidate_knows_its_park(self):
        self.assertIn("const parkAt = (x, y) => (PARKS.find(k => k.pieces.some(pc => inRing(x, y, pc.poly))) || {}).name || null;", PAGE)
        # 묶음은 가운데 점이 아니라 그 안 공장이 가장 많이 든 산단으로 본다(가운데 점이 산단 조각 사이 틈에 떨어질 수 있다)
        self.assertIn("CANDS.forEach(c => { const n = new Map(); (c.pts || [[c.x, c.y]]).forEach(([x, y]) => { const k = parkAt(x, y); n.set(k, (n.get(k) || 0) + 1); }); c.park = [...n].sort((a, b) => b[1] - a[1])[0][0]; });", PAGE)
        self.assertIn("const areaShare = (t, zid, name) =>", PAGE)  # 산단 전체에 고르게 둔 배출원(제3산단)의 몫은 suspects.json areaParks 로 안다

    def test_park_of_candidate_never_dropped(self):
        self.assertIn("const share = CANDS.filter(c => c.park === k.name).reduce((a, c) => a + candShare(t, z.id, c), 0) + areaShare(t, z.id, k.name);", PAGE)

    def test_candidate_row_says_park(self):
        self.assertIn('<td class="note">${x.park ? `${escH(x.park)} 안` : "산업단지 밖"}</td>', PAGE)  # 후보 표의 「산업단지」 칸


class SyncTest(unittest.TestCase):
    def test_choosing_one_follows_the_other(self):
        self.assertIn("if (S.syncCand) { const j = cands.findIndex(x => x.park === S.park); if (j >= 0) S.cand = j; }", PAGE)
        self.assertIn("if (S.syncPark && c && c.park) S.park = c.park;", PAGE)
        self.assertIn("S.park = el.dataset.park; S.syncCand = true; render();", PAGE)  # 산단 고르기
        self.assertIn("else if (d.cand != null) { S.cand = +d.cand; S.syncPark = true; }", PAGE)  # 후보 고르기
        self.assertIn("else if (d.z) { S.zone = d.z; S.cand = 0; S.syncPark = true; S.sAll = false; SV = null; }", PAGE)  # 동 바꾸기 → 후보 A의 산단
        self.assertIn("else if (d.sall != null) { S.sAll = true; S.cand = 0; S.syncPark = true; SV = null; }", PAGE)  # 대상 동 전체로 → 후보 A의 산단

    def test_default_park_is_the_chosen_candidates(self):
        self.assertIn("S.park = c && c.park ? c.park : parks.length ? parks[0].name : null;", PAGE)


class ParkCardLinkTest(unittest.TestCase):
    def test_link_lists_candidates_or_reason(self):
        self.assertIn("function parkLink(k, cands, { where, share })", PAGE)  # 동 하나면 그 동, 전체면 냄새가 닿는 동들의 평균 몫
        # 「후보 A, B, C가 이 산단 안에 있어요.」(2026-12-16 이찬영 요청). 글자마다 단추이고, 화면 읽기에는 「후보 A」로 읽힌다
        self.assertIn('`<div class="pklink">후보 ${inK.map(([, i]) => `<button type="button" class="go" data-cand="${i}" aria-pressed="${i === S.cand}" aria-label="후보 ${LETTER[i]}">${LETTER[i]}</button>`).join(", ")}가 이 산단 안에 있어요.</div>`', PAGE)
        self.assertNotIn("의심 후보 목록의 ${inK", PAGE)
        self.assertIn("이 산단 안 배출원 점의 예측 냄새 비중(가장 큰 묶음 ${pctText(top)})이 의심 후보 3곳보다 작아 목록에 들지 않았어요.", PAGE)  # 2026-12-16 「몫」을 「비중」으로
        self.assertIn("예측은 이 산단 전체에 냄새를 고르게 나눠 계산해요. 공장 하나하나의 자리를 쓰지 않아 의심 후보 목록에는 나오지 않아요.", PAGE)  # 제3산단
        self.assertIn("이 시각 예측 계산에서 ${where} 냄새에 닿지 않는 산단이에요.", PAGE)
        self.assertNotIn("빨간 부채꼴", PAGE)  # 바람 위쪽 부채꼴로 거르지 않고 그리지도 않는다(2026-12-15)

    def test_empty_messages_point_to_each_other(self):
        self.assertIn('" 의심 후보는 모두 산업단지 경계 밖에 있어요."', PAGE)
        self.assertIn("전체에 고르게 둔 가정)에서만 와요. 「의심되는 산업단지」 칸에서 공개 자료로 볼 수 있어요.", PAGE)

    def test_focus_stays_on_link_button(self):
        self.assertIn('if (el.closest(".pklink") && el.dataset.cand != null) return `.pklink [data-cand="${el.dataset.cand}"]`;', PAGE)


if __name__ == "__main__":
    unittest.main()

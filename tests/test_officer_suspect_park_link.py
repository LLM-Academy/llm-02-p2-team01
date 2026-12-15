"""구청 화면 의심 구역 탭: 「바람 위쪽 산업단지」 ↔ 「의심 후보 목록」 잇기(2026-12-14 이찬영 요청, 화면 코드 확인).

- 두 칸은 같은 빨간 부채꼴(WEDGE)을 쓴다. 후보(점)가 든 산단을 c.park 로 적어 두 칸을 잇는다.
- 후보를 고르면 산단 칸이 그 산단으로, 산단을 고르면 그 안의 첫 후보로 같이 바뀐다.
- 산단 안에 후보가 없으면 까닭(부채꼴 밖 · '다른 산업단지'로만 계산 · 예측에 넣지 않음)을 적는다.
- 부채꼴 안 후보가 든 산단은 산단 칸에서 빠지지 않는다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")


class ParkOfCandidateTest(unittest.TestCase):
    def test_each_candidate_knows_its_park(self):
        self.assertIn("CANDS.forEach(c => { c.park = (PARKS.find(k => k.pieces.some(pc => inRing(c.x, c.y, pc.poly))) || {}).name || null; });", PAGE)
        self.assertIn("const SRC_PARKS = PARKS.filter(k => k.pieces.some(pc => pc.src))", PAGE)  # 예측의 '다른 산업단지'

    def test_park_of_candidate_in_wedge_never_dropped(self):
        self.assertIn("CANDS.forEach(c => { if (c.park === k.name) { const w = wedgeOf(t, p, c); if (w.in) dist = Math.min(dist, w.dist); } });", PAGE)

    def test_candidate_row_says_park(self):
        self.assertIn('${x.park ? `<br><span class="note">${escH(x.park)} 경계 안</span>` : ""}', PAGE)


class SyncTest(unittest.TestCase):
    def test_choosing_one_follows_the_other(self):
        self.assertIn("if (S.syncCand) { const j = cands.findIndex(x => x.park === S.park); if (j >= 0) S.cand = j; }", PAGE)
        self.assertIn("if (S.syncPark && c && c.park) S.park = c.park;", PAGE)
        self.assertIn("S.park = el.dataset.park; S.syncCand = true; render();", PAGE)  # 산단 고르기
        self.assertIn("else if (d.cand != null) { S.cand = +d.cand; S.syncPark = true; }", PAGE)  # 후보 고르기
        self.assertIn('S.zone = e.target.value; S.cand = 0; S.syncPark = true;', PAGE)  # 동 바꾸기 → 후보 A의 산단

    def test_default_park_is_the_chosen_candidates(self):
        self.assertIn("S.park = c && c.park ? c.park : parks.length ? parks[0].name : null;", PAGE)


class ParkCardLinkTest(unittest.TestCase):
    def test_link_lists_candidates_or_reason(self):
        self.assertIn("function parkLink(k, cands, shareOf)", PAGE)
        self.assertIn('class="go" data-cand="${i}" aria-pressed="${i === S.cand}">후보 ${LETTER[i]}</button>', PAGE)
        self.assertIn("가 이 산단 안이에요.", PAGE)
        self.assertIn("이 산단 안의 배출원 점은 빨간 부채꼴 밖이라 의심 후보에 들지 않았어요.", PAGE)
        self.assertIn("예측은 이 산단 전체에 냄새를 고르게 나눠 계산해요. 공장 하나하나의 자리를 쓰지 않아 의심 후보 목록에는 나오지 않아요"
                      "(이 동 냄새 몫 '다른 산업단지' ${SRC_PARKS.join(\"·\")} 합계 ${shareOf(\"industry\")}%)", PAGE)  # 제3산단
        self.assertIn("배출원 자료가 없어 예측과 의심 후보 목록에 넣지 않은 산단이에요.", PAGE)

    def test_empty_messages_point_to_each_other(self):
        self.assertIn('" 의심 후보는 모두 산업단지 경계 밖에 있어요."', PAGE)
        self.assertIn("부채꼴에 걸친 ${parks.map(k => escH(k.name)).join(\"·\")}은 「바람 위쪽 산업단지」 칸에서 공개 자료로 볼 수 있어요.", PAGE)

    def test_focus_stays_on_link_button(self):
        self.assertIn('if (el.closest(".pklink") && el.dataset.cand != null) return `.pklink [data-cand="${el.dataset.cand}"]`;', PAGE)


if __name__ == "__main__":
    unittest.main()

"""구청 화면 의심 구역 탭 정리(2026-12-16 이찬영 요청).

- 「의심 후보 목록」을 왼쪽 칸 맨 위에 둔다. 예전 「의심되는 사업장」 막대(예측 냄새 몫 5위까지)는 이 표에 합쳤다.
- 「대기배출시설 종별」 카드와 산업단지 칸의 「서구청 신고 현황」은 다른 칸과 겹쳐 뺐다(2026-12-16 이찬영 요청).
- 카드 아래 설명글(후보 몫·위치, 의심되던 시간 막대, 종별 기준, 서구청 정보공개 회신의 비공개 안내)과 출처는
  탭 맨 아래 「자세히」 한곳에 모은다(2026-12-16 이찬영 요청). 원인 확정이 아니라는 경고는 표 머리에 그대로 둔다.
  지도 옆 카드의 보는 법은 「지도 보는 법」으로 접는다.
- 역추적 지도의 동·산단 이름은 후보 점·이름표를 먼저 놓은 뒤, 그것이나 앞서 놓은 이름과 겹치면 그리지 않는다.
  가린 동 이름은 동에 마우스를 올리면 보인다(<title>).
  실제 화면에서 이름끼리, 이름과 후보 이름표가 겹치지 않는 것은 브라우저로 확인했다(2026-12-16).

실행: .venv/bin/python -m unittest discover -s tests
"""
import re
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parent.parent / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")


def body(name):
    m = re.search(r"\n(?:async )?function " + name + r"\(.*?\n}\n", PAGE, re.S)
    assert m, name
    return m.group(0)


class CandidateTableTest(unittest.TestCase):
    def test_table_is_first(self):
        b = body("renderSuspect")
        self.assertIn(": candTable(cands, parks, ctx, top5) + histCard(c, ctx) + parkCard(parks, cands, ctx) + inspectCard() + moreNotes(cands, top5, ctx, c, k, info);", b)

    def test_share_bar_in_table(self):
        b = body("candTable")
        self.assertIn('<span class="sbar" aria-hidden="true"><i style="width:${(x.share / max * 100).toFixed(1)}%;background:${i < 3 ? RANKC[i] : "#b9c3cd"}"></i></span><b>${pctText(x.share)}</b>', b)
        self.assertIn("max = Math.max(1, ...top5.map(x => x.share))", b)  # 막대 길이는 5곳 가운데 가장 큰 몫에 맞춘다

    def test_warning_stays_open(self):
        b = body("candTable")
        self.assertIn('<span class="warn">원인을 확정한 것이 아니에요. 점검 참고 자료예요.</span>', b)
        self.assertNotIn("<details", b)  # 설명은 탭 맨 아래 「자세히」로 옮겼다


class FoldedNotesTest(unittest.TestCase):
    def test_map_legend_folds(self):
        self.assertIn('<details class="more leg"><summary>지도 보는 법</summary>', body("renderSuspect"))

    def test_all_notes_and_sources_in_one_place(self):
        b = body("moreNotes")
        self.assertIn('<details class="more srcnote"><summary>자세히</summary>', b)
        for part in ['sec("의심 후보 목록", cands.length ? candNote(cands, top5, ctx) : "")',
                     'sec(`후보 ${LETTER[S.cand]}가 의심되던 시간`, c ? histNote(ctx) : "")',
                     'sec("대기배출시설", k && e && e.total ? GRADE_NOTE : "")',
                     'sec("서구청 정보공개 회신", g ? SEOGU_REPLY : "")',
                     'sec("출처", PK ?']:
            self.assertIn(part, b)
        self.assertIn('sec("3D 지도", S.s3d ?', b)  # 3D 지도 안내도 「자세히」로 내렸다(2026-12-16 이찬영 요청)
        self.assertNotIn("sm3d", PAGE)

    def test_cards_keep_no_note_lines(self):
        self.assertNotIn('<p class="note"', body("histCard"))
        self.assertNotIn("SEOGU_NOTE", PAGE)
        self.assertNotIn("info.seogu", body("parkCard"))  # 서구청 신고 현황 칸은 뺐다

    def test_no_t5_card_left(self):
        self.assertNotIn("t5row", PAGE)
        self.assertNotIn(".t5card", PAGE)


class MapNamesTest(unittest.TestCase):
    def test_names_placed_after_candidates(self):
        b = body("suspectMap")
        self.assertLess(b.index("const s = `후보 ${LETTER[i]} ${pctText(c.share)}`"), b.index("const names = ["))
        self.assertIn("if (over(b) > 0) return;", b)  # 조금이라도 겹치면 그리지 않는다
        self.assertIn("rank: k.name === S.park ? 0 : near.has(k.name) ? 1 : 4", b)  # 고른 산단 → 냄새가 온 산단 → … → 나머지 산단
        self.assertIn("rank: lq >= REACH_LV ? 2 + (5 - lq) / 10 : 3", b)  # 냄새가 닿는 동(단계가 높은 동 먼저) → 나머지 동

    def test_names_under_candidates(self):
        self.assertIn("${g}${lab}${dots}${top}</svg>", body("suspectMap"))

    def test_hidden_zone_names_have_tooltip(self):
        self.assertIn("<title>${q.name} · ${lq}단계 ${WORD[lq]} (예측)", body("suspectMap"))



class MapPanelTest(unittest.TestCase):
    """역추적 지도 칸은 테두리 없이 화면 바탕색과 같은 색이다(2026-12-16 이찬영 요청: 구분선 없애고 바탕색과 2D 지도색 맞추기)."""

    def test_no_border_and_page_background(self):
        rule = re.search(r"\n  \.smapbox \{([^}]*)\}", PAGE).group(1)
        self.assertIn("background: var(--bg)", rule)
        self.assertNotIn("border", rule)
        self.assertNotIn("#f1f2f4", PAGE)

    def test_map_card_has_no_share_line(self):
        b = body("renderSuspect")
        card = b[b.index('<div class="smcard">'):]
        self.assertNotIn("예측 냄새 몫 ${pctText(c.share)}", card)  # 몫은 후보 표와 지도 이름표에 있다


if __name__ == "__main__":
    unittest.main()

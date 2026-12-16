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
        self.assertIn(": candTable(cands, parks, ctx, top5) + histCard(c, ctx) + parkCard(parks, cands, ctx);", b)

    def test_share_bar_in_table(self):
        b = body("candTable")
        self.assertIn('<span class="sbar" aria-hidden="true"><i style="width:${(x.share / max * 100).toFixed(1)}%;background:${i < 3 ? RANKC[i] : "#b9c3cd"}"></i></span><b>${pctText(x.share)}</b>', b)
        self.assertIn("max = Math.max(1, ...top5.map(x => x.share))", b)  # 막대 길이는 5곳 가운데 가장 큰 몫에 맞춘다

    def test_no_warning_or_notes(self):
        # 2026-12-16 이찬영 요청: 탭 맨 아래 「자세히」(설명글·출처), 의심 후보 목록의 경고, 「예측」 칩을 뺐다
        b = body("candTable")
        self.assertNotIn('class="warn"', b)
        self.assertNotIn("<details", b)


class FoldedNotesTest(unittest.TestCase):
    def test_map_legend_folds(self):
        self.assertIn('<details class="more leg"><summary>지도 보는 법</summary>', body("renderSuspect"))

    def test_more_notes_removed(self):
        # 2026-12-16 이찬영 요청: 탭 맨 아래 「자세히」(설명글·출처), 의심 후보 목록의 경고, 「예측」 칩을 뺐다
        for w in ["moreNotes", "candNote", "histNote", "GRADE_NOTE", "SEOGU_REPLY", "DYE_ODOR", "srcnote", "<summary>자세히</summary>"]:
            self.assertNotIn(w, PAGE)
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
        self.assertNotIn("예측 냄새 비중 ${pctText(c.share)}", card)  # 비중은 후보 표와 지도 이름표에 있다


class WordingTest(unittest.TestCase):
    def test_share_is_called_odor_ratio(self):
        # 화면에 보이는 「냄새 몫」은 모두 「냄새 비중」으로 부른다(2026-12-16 이찬영 요청). 주석은 그대로 둔다
        code = [l for l in PAGE.split("\n") if not l.lstrip().startswith(("//", "/*", "*"))]
        self.assertEqual([l.strip()[:80] for l in code if "냄새 몫" in l or "몫이 있는 동" in l or "후보 몫 자료" in l], [])
        self.assertIn('${all ? "평균 냄새 비중" : "냄새 비중"}</th>', body("candTable"))
        self.assertIn('과 관계 · 예측 냄새 비중${ctx.all ? " 평균" : ""}</div>`', body("parkCard"))  # 파이 위 이름(2026-12-16 산단 단추를 파이로)
        self.assertIn('statBox("비중이 있는 동",', PAGE)
        self.assertIn("후보 ${LETTER[sel]} 예측 냄새 비중: ${say}", body("histCard"))  # 후보 역추적 꺾은선의 화면 읽기 글
        self.assertIn("기준, 예측 냄새 비중이 큰 의심 후보는", PAGE)  # 현황 리포트 의심 구역 문장

    def test_park_link_text_is_bigger(self):
        self.assertIn(".pklink { margin-top: 8px; font-size: 15px; line-height: 1.6; }", PAGE)  # 2026-12-16 이찬영 요청, 13px 에서


class FitTest(unittest.TestCase):
    """넓은 화면(두 칸)에서 의심 구역 탭이 스크롤 없이 한 화면에 들어간다(2026-12-16 이찬영 요청).
    배율은 화면 크기로만 정한다. 대상 동을 바꿔도 제목·글자 크기가 그대로여야 한다(2026-12-16 이찬영 요청).
    브라우저 확인(꺾은선·파이로 바꾼 뒤): 1440x900 은 0.978배이고, 전체·평리5동·평리6동을 번갈아 골라도 배율이 같고 스크롤이 생기지 않았다.
    꺾은선 가로축의 바람 글자를 뺀 뒤 카드 높이는 804px 이고, 대상 동 단추가 한 줄일 때 1440x900 은 1배다.
    (도넛 때는 1440x900 1배, 1440x780 0.888배, 1280x800 0.874배였다)"""

    def test_fit_rule(self):
        b = body("fitSus")
        self.assertIn("const SUS_FIT_MIN = 0.75, SUS_BODY_H = 804;", PAGE)  # 꺾은선(바람 글자 뺌)·파이로 바꾼 뒤 1440 넓이 전체 보기에서 다시 잰 카드 높이
        self.assertIn('col.style.zoom = "";', b)  # 잴 때는 원래 크기로
        self.assertIn('if (S.view !== "suspect" || !matchMedia("(min-width: 1101px)").matches) return;', b)  # 한 칸 화면은 줄이지 않고 스크롤한다
        self.assertIn("room = innerHeight - (col.getBoundingClientRect().top + scrollY) - 20 - 1", b)  # 지도 칸과 같은 아래 여백 20px
        # 지금 카드 높이가 아니라 기준 높이(머리 + SUS_BODY_H)로 재서, 대상 동을 바꿔도 배율이 그대로다
        self.assertIn("need = (head ? head.getBoundingClientRect().height : 0) + SUS_BODY_H;", b)
        self.assertIn("if (need > room) col.style.zoom = Math.max(SUS_FIT_MIN, Math.floor(room / need * 1000) / 1000);", b)
        self.assertNotIn("r.height", b)

    def test_fit_runs_on_render_and_resize(self):
        self.assertIn("  SM = { all, z, t, cands, zs, parks };\n  fitSus();\n  drawSusMap();", body("renderSuspect"))
        self.assertIn("smRaf = 0; fitSus(); drawSusMap();", PAGE)

    def test_bottom_gap_matches_map(self):
        self.assertIn("@media (min-width: 1101px) { body.sus main { padding-bottom: 20px; } }", PAGE)
        self.assertIn("@media (min-width: 1025px) { .smapbox { top: 20px; height: calc(100dvh - 40px); } }", PAGE)
        self.assertIn("@media print { .suscol { zoom: 1 !important; } }", PAGE)


if __name__ == "__main__":
    unittest.main()

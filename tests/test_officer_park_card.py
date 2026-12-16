"""구청 화면(public.html) 의심 구역 탭의 「의심되는 산업단지」(예전 「냄새가 온 산업단지」) 칸 약속(화면 코드 확인).

- 예측 계산에서 그 동 냄새에 몫이 있는 산단만, 몫이 큰 순서로 보인다(2026-12-15, 바람 위쪽 부채꼴을 쓰지 않는다).

- 산단 정보는 공개 자료 집계 파일(/data/parks.js)에서만 읽고, 출처와 기준일을 함께 적는다.
- 자료가 없으면 '자료 없음'으로 보인다. 용도지역은 국토교통부 표의 면적 비율 막대로 보인다.
- 지도에는 산단 경계를 냄새 단계 색이 아닌 회색 빗금으로 그린다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import re
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")


def body_of(name):
    m = re.search(r"\nfunction " + name + r"\(.*?\n}\n", PAGE, re.S)
    assert m, name
    return m.group(0)


class ParkCardTest(unittest.TestCase):
    def test_reads_public_aggregate_file_only(self):
        self.assertIn('<script src="/data/parks.js"></script>', PAGE)
        self.assertIn("const PK = window.SUMGIL_PARKS || null;", PAGE)
        self.assertNotIn("회사명", PAGE)

    def test_card_shows_sources_and_missing_data(self):
        self.assertIn("출처: ${PK.meta.sources.map(", PAGE)
        self.assertIn('"자료 없음"', PAGE)
        self.assertIn("function luHtml(lu)", PAGE)  # 용도지역 막대, 자료가 없으면 '자료 없음'
        self.assertIn("자료 없음(국토교통부 표가 대구 단지만 담고 있어요)", PAGE)
        self.assertIn("이 시각 예측 계산에서 ${ctx.where} 냄새를 보낸 산업단지가 없어요.", PAGE)

    def test_seogu_disclosure_counts_and_note(self):
        """서구청 정보공개 회신(2026-12): 산업단지 칸의 「서구청 신고 현황」(악취배출업소·24시간 조업 수)은 다른 칸과 겹쳐 뺐다(2026-12-16 이찬영 요청).
        악취배출업소 수는 의심 후보 목록 설명(염색산단 묶음)에, 비공개·부존재 안내는 탭 맨 아래 「자세히」에 남는다."""
        self.assertNotIn('statBox("악취배출업소"', PAGE)
        self.assertNotIn('class="slabel">서구청 신고 현황', PAGE)
        # 비공개·부존재 안내는 「자세히」에 있다가 「자세히」째 뺐다(2026-12-16 이찬영 요청: 탭 맨 아래 「자세히」(설명글·출처), 의심 후보 목록의 경고, 「예측」 칩을 뺐다)
        self.assertNotIn("SEOGU_REPLY", PAGE)

    def test_dye_candidates_note_park_wide_odor_count(self):
        """염색산단 묶음 후보 옆에 근거를 적는다: 신고 악취배출업소를 묶은 것이고, 세기는 하루 조업시간에 비례한다."""
        # 이 설명은 「자세히」 안에 있다가 「자세히」째 뺐다(2026-12-16 이찬영 요청: 탭 맨 아래 「자세히」(설명글·출처), 의심 후보 목록의 경고, 「예측」 칩을 뺐다). 후보 표의 「신고 업소 n곳」 칸은 남는다
        self.assertNotIn("DYE_ODOR", PAGE)
        self.assertNotIn("function candNote", PAGE)

    def test_parks_drawn_with_grey_hatch_and_selectable_by_button(self):
        self.assertIn('<pattern id="pkh"', PAGE)
        self.assertIn('fill="url(#pkh)"', PAGE)
        self.assertIn('data-park="${escH(g.x.name)}" aria-pressed="${g.x === k}"', body_of("parkPie"))  # 산단 고르기는 파이 옆 줄 단추(2026-12-16 이찬영 요청, 예전 머리 단추)
        self.assertIn("function parksOf(t, z)", PAGE)
        self.assertIn("}).filter(k => k.share > 0).sort((a, b) => b.share - a.share);", PAGE)  # 냄새를 보낸 산단만, 몫이 큰 순서
        self.assertIn("${escH(g.x.name)}<b>${pctText(g.x.share)}</b></button>", body_of("parkPie"))  # 줄마다 예측 냄새 비중


if __name__ == "__main__":
    unittest.main()

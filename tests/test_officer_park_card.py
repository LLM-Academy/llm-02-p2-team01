"""구청 화면(public.html) 의심 구역 탭의 「의심되는 산업단지」(예전 「냄새가 온 산업단지」) 칸 약속(화면 코드 확인).

- 예측 계산에서 그 동 냄새에 몫이 있는 산단만, 몫이 큰 순서로 보인다(2026-12-15, 바람 위쪽 부채꼴을 쓰지 않는다).

- 산단 정보는 공개 자료 집계 파일(/data/parks.js)에서만 읽고, 출처와 기준일을 함께 적는다.
- 자료가 없으면 '자료 없음'으로 보인다. 용도지역은 국토교통부 표의 면적 비율 막대로 보인다.
- 지도에는 산단 경계를 냄새 단계 색이 아닌 회색 빗금으로 그린다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")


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

    def test_parks_drawn_with_grey_hatch_and_selectable_by_button(self):
        self.assertIn('<pattern id="pkh"', PAGE)
        self.assertIn('fill="url(#pkh)"', PAGE)
        self.assertIn('data-park="${escH(x.name)}" aria-pressed=', PAGE)
        self.assertIn("function parksOf(t, z)", PAGE)
        self.assertIn("}).filter(k => k.share > 0).sort((a, b) => b.share - a.share);", PAGE)  # 냄새를 보낸 산단만, 몫이 큰 순서
        self.assertIn("${escH(x.name)} ${pctText(x.share)}</button>", PAGE)  # 산단 단추에 예측 냄새 몫


if __name__ == "__main__":
    unittest.main()

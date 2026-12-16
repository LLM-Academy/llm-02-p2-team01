"""의심 구역 탭의 산업단지 정보 집계(scripts/export_park_info.py)와 화면에 쓰는 자료 파일(prototype/data/parks.js).

- 산단별 집계 숫자만 담고 회사 이름은 담지 않는다(로그인 없이도 받아지는 파일이라서).
- 생산품 낱말은 한 공장에서 여러 번 나와도 1로 세고, 너무 흔한 말은 뺀다.
- 업종 이름이 비면 '업종 기록 없음', 띄어쓰기만 다른 이름은 하나로 모은다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import csv
import io
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import export_park_info as P  # noqa: E402

JS = (ROOT / "prototype" / "data" / "parks.js").read_text(encoding="utf-8")
DATA = json.loads(JS[JS.index("{"):JS.rindex("}") + 1])


class ProductWordsTest(unittest.TestCase):
    def test_counts_each_factory_once_and_joins_spaces(self):
        words = dict(P.product_words(["폴리에스텔 염색, 폴리에스텔염색", "폴리에스텔염색 / 나염", "나염(날염), 부품"]))
        self.assertEqual(words["폴리에스텔염색"], 2)  # 첫 공장에서 두 번 나와도 1
        self.assertEqual(words["나염"], 2)
        self.assertNotIn("부품", words)  # 너무 흔한 말

    def test_sorted_by_count_then_word(self):
        self.assertEqual(P.product_words(["가나", "다라", "다라", "마바"], top=2), [["다라", 2], ["가나", 1]])


class SeoguStatsTest(unittest.TestCase):
    """서구청 정보공개 회신(염색산단 배출업소 현황): 사업장 이름으로 겹친 줄을 1곳으로 세고, 이름은 내보내지 않는다."""

    def test_counts_each_site_once_and_splits_24h(self):
        s = P.seogu_stats([("가", 24), ("가", 24), ("나", 10), ("다", 8)], [("가",), ("가",), ("나",)])
        self.assertEqual(s, {"asof": "2026-12-01 기준", "odor": 2, "sites": 3, "allday": 1, "partday": 2})

    def test_only_dye_park_has_seogu_counts_and_no_names(self):
        g = DATA["parks"]["염색산단"]["seogu"]
        self.assertEqual(set(g), {"asof", "odor", "sites", "allday", "partday"})
        self.assertEqual(g["allday"] + g["partday"], g["sites"])
        self.assertEqual([k for k, v in DATA["parks"].items() if "seogu" in v], ["염색산단"])
        self.assertIn("서구청", " ".join(x["label"] for x in DATA["meta"]["sources"]))
        import openpyxl
        wb = openpyxl.load_workbook(P.SEOGU, read_only=True)
        names = {str(r[2]).strip() for ws in wb.worksheets[:2] for r in ws.iter_rows(min_row=3, values_only=True) if r[0] and r[2]}
        self.assertGreater(len(names), 50)
        blob = json.dumps(DATA["parks"], ensure_ascii=False)  # 서구청 표의 회사 이름이 새지 않는다
        self.assertEqual([n for n in names if n in blob], [])


class EmitterStatsTest(unittest.TestCase):
    def test_missing_and_spacing_variants_of_industry(self):
        P.SPACED["도장및기타피막처리업"] = "도장 및 기타 피막처리업"
        e = P.emitter_stats([("A", "도장및기타피막처리업", "4종"), ("A", "도장 및 기타 피막처리업", "5종"), ("A", float("nan"), "5종")])["A"]
        self.assertEqual(e["total"], 3)
        self.assertEqual(e["industry"], [["도장 및 기타 피막처리업", 2], ["업종 기록 없음", 1]])
        self.assertEqual(e["grade"], [0, 0, 0, 1, 2])  # 1종~5종 순서


class BuildTest(unittest.TestCase):
    def test_shared_outside_and_empty_parks(self):
        data = P.build({"성서지방산업단지": {"factories": 10, "products": []}}, {}, {"성서1": "일반산업단지"})["parks"]
        self.assertEqual(data["성서1차산단"]["factories"]["shared"], "성서지방산업단지 1·2·3차 합계")
        self.assertIsNone(data["왜관3산단"]["emitters"])  # 대구시 자료 밖
        self.assertEqual(data["서대구산단"]["emitters"], {"total": 0, "industry": [], "grade": [0, 0, 0, 0, 0]})
        self.assertIsNone(data["서대구산단"]["factories"])  # 자료가 없으면 화면이 '자료 없음'


class LanduseTest(unittest.TestCase):
    def test_matches_names_with_suffix_and_skips_others(self):
        rows = [["서대구산업단지[재생사업지구]", 100.0, 80.0, 5.0, 0.0, 15.0, 0.0], ["성서1차일반산업단지[재생사업지구]", 10.0, 10.0, 0, 0, 0, 0],
                ["성서3차일반산업단지", 20.0, 20.0, 0, 0, 0, 0], ["대구국가산업단지", 50.0, 50.0, 0, 0, 0, 0]]
        lu = P.landuse_stats(rows)
        self.assertEqual(lu["서대구"], {"total": 100, "area": [80, 5, 0, 15, 0]})
        self.assertEqual(set(lu), {"서대구", "성서1", "성서3"})  # 우리 지도에 없는 단지는 뺀다

    def test_file_has_our_parks_and_areas_add_up(self):
        lu = P.landuse_stats(P.read_landuse())
        self.assertEqual(set(lu), set(P.LANDUSE_NAMES))
        for v in lu.values():
            self.assertAlmostEqual(sum(v["area"]), v["total"], delta=2)
        self.assertIsNone(DATA["parks"]["왜관3산단"]["landuse"])


class ParksFileTest(unittest.TestCase):
    def test_names_match_map_parks(self):
        d = (ROOT / "prototype" / "data" / "data.js").read_text(encoding="utf-8")
        names = {p["name"] for p in json.loads(d[d.index("{"):d.rindex("}") + 1])["parks"]}
        self.assertEqual(set(DATA["parks"]), names)

    def test_every_park_has_sources_and_numbers_only(self):
        self.assertEqual(len(DATA["meta"]["sources"]), 5)
        for name, p in DATA["parks"].items():
            self.assertEqual(set(p) - {"seogu"}, {"official", "type", "factories", "emitters", "landuse"})
            self.assertTrue("seogu" not in p or name == P.SEOGU_PARK)

    def test_no_company_names(self):
        raw = P.FACTORIES.read_bytes()
        try:
            txt = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            txt = raw.decode("cp949")
        wanted = {official for _, official in P.PARKS.values()}
        names = {r["회사명"].strip() for r in csv.DictReader(io.StringIO(txt)) if (r.get("단지명") or "").strip() in wanted and len(r["회사명"].strip()) >= 4}
        self.assertGreater(len(names), 1000)
        blob = json.dumps(DATA["parks"], ensure_ascii=False)  # 출처 이름(한국산업단지공단, 대구광역시)은 빼고 산단 값만 본다
        self.assertEqual([n for n in names if n in blob], [])


if __name__ == "__main__":
    unittest.main()

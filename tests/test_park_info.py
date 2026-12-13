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
        self.assertEqual(len(DATA["meta"]["sources"]), 4)
        for p in DATA["parks"].values():
            self.assertEqual(set(p), {"official", "type", "factories", "emitters", "landuse"})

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

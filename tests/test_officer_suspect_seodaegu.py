"""구청 화면 의심 구역: 서대구산단 사업장 점을 의심 후보에 넣기(2026-12-15 이찬영 요청).

- 확산 모델은 서대구산단 냄새를 산단 안 섬유 염색·가공 사업장 19곳 자리에서 내보낸다(scripts/odor_model_v1.py industry_points).
  지도 자료(data.js)의 sources 에는 염색산단 공장 점만 있어, 그 점을 prototype/data/emitters.js 로 따로 내보낸다(scripts/export_emitters.py).
- emitters.js 는 로그인 없이 받아지므로 이름·주소 없이 좌표만 담는다.
- 구청 화면은 이 점을 염색산단 공장처럼 500m 칸으로 묶어 「서대구산단 사업장 묶음」 후보로 본다.
- 제3산단은 모델이 산단 안에 고르게 나눠 계산해 점이 없다. 산업단지 칸이 그 까닭을 적는다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import csv
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import export_emitters as E  # noqa: E402

PAGE = (ROOT / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")
EMIT_JS = (ROOT / "prototype" / "data" / "emitters.js").read_text(encoding="utf-8")
EMIT = json.loads(re.search(r"window\.SUMGIL_EMITTERS = (\{.*\});", EMIT_JS, re.S).group(1))
DATA_JS = (ROOT / "prototype" / "data" / "data.js").read_text(encoding="utf-8")
DATA = json.loads(re.search(r"=\s*(\{.*\})\s*;?\s*$", DATA_JS, re.S).group(1))


def in_ring(x, y, r):
    c, j = False, len(r) - 1
    for i in range(len(r)):
        (xi, yi), (xj, yj) = r[i], r[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            c = not c
        j = i
    return c


class EmittersFileTest(unittest.TestCase):
    def test_same_points_as_the_model(self):
        """모델이 읽는 CSV 와 같은 점, 같은 변환이다(파일이 최신인지)."""
        with E.SRC.open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(EMIT["industry"], E.points(rows))
        self.assertEqual(sum(r["park"] == "서대구" for r in rows), 19)
        self.assertTrue(all(p["park"] == "서대구산단" for p in EMIT["industry"]))

    def test_no_names_only_coordinates(self):
        self.assertTrue(EMIT_JS.startswith("// scripts/export_emitters.py 가 만든 파일이다. 직접 고치지 않는다."))
        self.assertTrue(all(set(p) == {"park", "x", "y"} for p in EMIT["industry"]))

    def test_points_are_inside_the_park_on_the_map(self):
        pieces = [pc["poly"] for pc in DATA["parks"] if pc["name"] == "서대구산단"]
        self.assertTrue(pieces)
        self.assertTrue(all(any(in_ring(p["x"], p["y"], r) for r in pieces) for p in EMIT["industry"]))


class OfficerPageTest(unittest.TestCase):
    def test_page_loads_the_points(self):
        self.assertIn('<script src="/data/parks.js"></script>\n<script src="/data/emitters.js"></script>', PAGE)
        self.assertIn("const IND_PTS = (EM && EM.industry) || [];", PAGE)

    def test_points_become_grouped_candidates(self):
        self.assertIn('D.sources.forEach(([x, y]) => add("dye", x, y));', PAGE)
        self.assertIn('IND_PTS.forEach(q => add("industry", q.x, q.y));', PAGE)
        self.assertIn("const id = `${group}:${Math.floor(x / CELL)},${Math.floor(y / CELL)}`, c = cells[id]", PAGE)  # 종류가 다른 점은 한 칸에 섞지 않는다(id 는 suspects.js 후보 id 와 같다)
        self.assertIn('c.group === "industry" ? `${c.park || "다른 산업단지"} 사업장 묶음`', PAGE)

    def test_candidate_texts(self):
        self.assertIn('x.group === "industry" ? `사업장 ${x.n}곳`', PAGE)  # 후보 표의 「규모」 칸
        # 지도 카드의 「몫 · 묶음 가운데 위치」 줄은 뺐다(몫은 후보 표·지도 이름표와 겹친다, 2026-12-16 이찬영 요청). 묶음 자리 안내는 「지도 보는 법」에 둔다
        self.assertNotIn("곳의 가운데 위치예요", PAGE)
        self.assertIn("사업장 묶음은 묶인 업소들의 가운데에 찍었어요.", PAGE)
        self.assertIn("냄새는 위치를 점으로 알 수 없는 배출원(", PAGE)  # 후보가 없으면 산단 전체에 둔 배출원(제3산단)에서만 오는 때다
        # 후보 표의 몫은 후보 하나의 예측 몫이다(종류 합계가 아니다, 2026-12-15)
        self.assertIn('"예측 냄새 몫"은 그 시각 ${z.name} 냄새(확산 계산) 가운데 이 후보에서 온 비율이에요.', PAGE)

    def test_map_draws_the_points(self):
        self.assertIn("D.sources.concat(IND_PTS.map(q => [q.x, q.y])).forEach(", PAGE)
        self.assertIn("회색 점은 염색산단 신고 악취배출업소와 서대구산단 염색·가공 사업장 위치,", PAGE)

    def test_old_wrong_text_is_gone(self):
        """서대구산단은 점 자료가 있다. '공장 위치 점 자료가 없어'는 틀린 말이라 뺐다."""
        self.assertNotIn("공장 위치 점 자료가 없어", PAGE)


if __name__ == "__main__":
    unittest.main()

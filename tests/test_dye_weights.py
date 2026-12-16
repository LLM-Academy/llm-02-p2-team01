"""염색산단 공장 세기 비율(scripts/build_dye_weights.py, scripts/odor_model_v1.py dye_shares).

- 서구청에 악취배출업소로 신고한 곳만 배출원으로 두고, 세기는 하루 조업시간에 비례한다(합계 1).
- 이름이 같으면 그 공장, 없으면 같은 주소(도로명 + 건물번호)의 공장 자리에 둔다. 같은 업소는 한 번만 센다.
- 만든 표(data/processed/dye_source_weights.csv)에는 회사 이름을 적지 않는다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import csv
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from scripts import build_dye_weights as W  # noqa: E402

GEO = [{"순번": "1", "회사명": "(주)가나염색", "공장주소": "대구광역시 서구 염색공단로 10 (비산동)"},
       {"순번": "2", "회사명": "다라섬유", "공장주소": "대구광역시 서구 염색공단로21길 8, 다라섬유 (비산동)"},
       {"순번": "3", "회사명": "마바텍스", "공장주소": "대구광역시 서구 달서천로 5 (비산동)"},
       {"순번": "4", "회사명": "사아직물", "공장주소": "대구광역시 서구 달서천로 7 (비산동)"}]


class AssignTest(unittest.TestCase):
    def test_name_then_address_and_hours(self):
        air = [("㈜가나염색", "대구광역시 서구 염색공단로 10", 24), ("주식회사 새이름", "대구광역시 서구 염색공단로21길 8 (비산동)", 8), ("사아직물", "x", 12)]
        odor = [("㈜ 가나염색", "대구광역시 서구 염색공단로 10"), ("주식회사 새이름", "대구광역시 서구 염색공단로21길 8 (비산동)")]
        got = W.assign(GEO, air, odor)
        self.assertEqual(got, {"1": {"hours": 24, "by": "name"}, "2": {"hours": 8, "by": "addr"}})  # 신고하지 않은 3·4번은 없다

    def test_same_business_counted_once(self):
        air = [("가나염색", "a", 10), ("가나염색", "a", 24)]
        odor = [("가나염색", "대구광역시 서구 염색공단로 10"), ("(주)가나염색 ", "대구광역시 서구 염색공단로 10")]
        self.assertEqual(W.assign(GEO, air, odor), {"1": {"hours": 24, "by": "name"}})  # 두 줄이면 큰 조업시간, 한 번만

    def test_business_missing_from_factory_list_is_not_placed(self):
        """등록 공장 명단에 자리가 없는 신고 업소(연구원)와 따로 배출원으로 둔 처리장은 넣지 않는다."""
        air = [("연구원", "b", 8), ("공단 공동폐수1처리장", "c", 24)]
        odor = [("연구원", "대구광역시 서구 없는로 117 (비산동)"), ("공단 공동폐수1처리장", "대구광역시 서구 다른로 2")]
        self.assertEqual(W.assign(GEO, air, odor), {})

    def test_road_key_keeps_building_number_whole(self):
        self.assertEqual(W.road_key("대구광역시 서구 염색공단로 117 (비산동)"), ("염색공단로", "117"))
        self.assertEqual(W.road_key("대구광역시 서구 염색공단로21길 20-14"), ("염색공단로21길", "20-14"))

    def test_no_hours_means_not_placed(self):
        self.assertEqual(W.assign(GEO, [], [("다라섬유", "대구광역시 서구 염색공단로21길 8")]), {})


class FileTest(unittest.TestCase):
    def test_file_has_ids_and_hours_only(self):
        rows = list(csv.DictReader((ROOT / "data" / "processed" / "dye_source_weights.csv").open(encoding="utf-8")))
        self.assertEqual(list(rows[0]), ["순번", "hours", "by"])  # 회사 이름·주소 없음
        self.assertGreater(len(rows), 50)
        self.assertTrue(all(0 < int(r["hours"]) <= 24 and r["by"] in ("name", "addr") for r in rows))
        geo, air, odor = W.read_inputs()
        self.assertEqual({r["순번"]: {"hours": int(r["hours"]), "by": r["by"]} for r in rows}, W.assign(geo, air, odor))  # 표를 다시 만들어도 같다

class ShareTest(unittest.TestCase):
    def test_shares_follow_hours_and_sum_to_one(self):
        import odor_model_v1 as M
        self.assertEqual(M.dye_shares([24, 0, 8], 3), [0.75, 0.0, 0.25])
        self.assertEqual(M.dye_shares(None, 4), [0.25] * 4)  # 표가 없으면 예전처럼 같은 세기(가정)
        if M.PARK is not None:  # 실제 지리일 때: 신고 업소만 배출원이고 합계 1
            dye = [s for s in M.SOURCES if M.GROUPS[s[3]]["id"] == "dye"]
            n = sum(1 for _ in csv.DictReader((ROOT / "data" / "processed" / "dye_source_weights.csv").open(encoding="utf-8")))
            self.assertEqual(len(dye), n)
            self.assertAlmostEqual(sum(s[2] for s in dye), 1.0, places=9)
            self.assertAlmostEqual(max(s[2] for s in dye) / min(s[2] for s in dye), 3.0, places=6)  # 24시간 / 8시간


if __name__ == "__main__":
    unittest.main()

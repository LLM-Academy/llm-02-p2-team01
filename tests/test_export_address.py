"""장소 찾기 주소 목록(scripts/export_address.py)의 주소 읽기."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import export_address as A  # noqa: E402


class Road(unittest.TestCase):
    def test_plain_road_address(self):
        self.assertEqual(A.parse_road("대구광역시 서구 국채보상로 341 (평리동)"), ("국채보상로", 341, 0))

    def test_numbered_gil_with_sub_number(self):
        self.assertEqual(A.parse_road(" 대구광역시 서구 평리로12길 5-3"), ("평리로12길", 5, 3))

    def test_dong_in_brackets_is_not_taken_as_road(self):
        self.assertEqual(A.parse_road("대구광역시 북구 침산로 10 (침산동, 무슨아파트로 1)"), ("침산로", 10, 0))

    def test_empty_or_no_number(self):
        self.assertIsNone(A.parse_road(""))
        self.assertIsNone(A.parse_road(None))
        self.assertIsNone(A.parse_road("대구광역시 서구 평리동"))


class Jibun(unittest.TestCase):
    def test_pnu_round_trip(self):
        rec = {"platGbCd": "1", "bun": "0047", "ji": "0000"}
        pnu = A.pnu_of("27290106", rec)
        self.assertEqual(pnu, "2729010600200470000")
        self.assertEqual(A.jibun_of(pnu), ("27290106", 1, 47, 0))  # 산 47


if __name__ == "__main__":
    unittest.main()

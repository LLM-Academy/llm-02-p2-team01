"""지하 구조물 가려내기(scripts/bldg_filter.py) 검사."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from bldg_filter import STATION_MIN_AREA, STATION_NEAR_M, is_underground  # noqa: E402

STATIONS = ((1683.0, -1661.0),)


class UndergroundTest(unittest.TestCase):
    def test_name_with_jiha_and_no_ground_floor_is_underground(self):
        self.assertTrue(is_underground({"bld_nm": "대구지하철2호선 두류역", "grnd_flr": "0", "ugrnd_flr": "0"}, stations=()))
        self.assertTrue(is_underground({"bld_nm": "대신지하상가", "grnd_flr": "0", "ugrnd_flr": "1"}, stations=()))

    def test_basement_only_is_underground(self):
        self.assertTrue(is_underground({"bld_nm": "", "grnd_flr": "0", "ugrnd_flr": "2"}, stations=()))

    def test_any_ground_floor_keeps_the_building(self):
        self.assertFalse(is_underground({"bld_nm": "지하상가 위 건물", "grnd_flr": "4", "ugrnd_flr": "2"}, stations=()))
        self.assertFalse(is_underground({"bld_nm": "", "grnd_flr": "38"}, 5000, 1683, -1661, STATIONS))

    def test_unknown_floors_alone_is_an_ordinary_building(self):
        # 지상 층수 0은 대부분 층수를 모르는 보통 건물이다
        self.assertFalse(is_underground({"bld_nm": "", "grnd_flr": "0", "ugrnd_flr": "0"}, 120, 0, 0, STATIONS))
        self.assertFalse(is_underground({"grnd_flr": None, "ugrnd_flr": ""}, 5000, 3000, 3000, STATIONS))

    def test_big_unnamed_footprint_at_an_underground_station_is_underground(self):
        props = {"bld_nm": "", "grnd_flr": "0", "ugrnd_flr": "0"}
        self.assertTrue(is_underground(props, STATION_MIN_AREA, 1693, -1656, STATIONS))
        self.assertFalse(is_underground(props, STATION_MIN_AREA - 1, 1693, -1656, STATIONS))            # 작으면 둔다
        self.assertFalse(is_underground(props, 5000, 1683 + STATION_NEAR_M + 1, -1661, STATIONS))       # 멀면 둔다
        self.assertFalse(is_underground({**props, "bld_nm": "○○상가"}, 5000, 1693, -1656, STATIONS))    # 이름이 있으면 둔다

    def test_bad_numbers_do_not_crash(self):
        self.assertFalse(is_underground({"grnd_flr": "모름", "ugrnd_flr": "-"}, stations=()))


if __name__ == "__main__":
    unittest.main()

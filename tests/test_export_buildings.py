"""건물 바닥 모양 파일(prototype/data/buildings.bin) 만들기 도우미 테스트.

실행: .venv/bin/python -m unittest discover -s tests
원자료(data/raw/buildings/)가 없어도 도는 것만 둔다.
"""
import struct
import sys
import unittest
from pathlib import Path

from shapely.geometry import MultiPolygon, Polygon

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import export_buildings as B  # noqa: E402


def signed_area(pts):
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1])) / 2


def unshift(r):
    """파일 좌표(UNIT 칸, 범위 가운데 ORIGIN 을 뺀 값) → 지도 좌표 UNIT 칸"""
    ox, oy = round(B.ORIGIN[0] * B.UNIT), round(B.ORIGIN[1] * B.UNIT)
    return sorted((x + ox, y + oy) for x, y in r)


class Ring(unittest.TestCase):
    def test_ring_is_counterclockwise_in_quarter_metres_without_closing_point(self):
        clockwise = Polygon([(0, 0), (0, 10), (20, 10), (20, 0)])
        r = B.ring(clockwise)
        self.assertEqual(len(r), 4)
        self.assertEqual(unshift(r), [(0, 0), (0, 40), (80, 0), (80, 40)])
        self.assertGreater(signed_area(r), 0)

    def test_courtyard_is_filled_and_largest_piece_wins(self):
        donut = Polygon([(0, 0), (30, 0), (30, 30), (0, 30)], [[(10, 10), (20, 10), (20, 20), (10, 20)]])
        small = Polygon([(100, 100), (104, 100), (104, 104), (100, 104)])
        r = B.ring(MultiPolygon([small, donut]))
        self.assertEqual(unshift(r), [(0, 0), (0, 120), (120, 0), (120, 120)])

    def test_corners_of_the_range_fit_int16(self):
        """넓힌 범위(가로 16km)의 네 모서리 건물도 int16(±32,767) 안에 적힌다. 가운데를 빼지 않으면 서쪽 끝이 넘친다"""
        x0, y0, x1, y1 = B.G.box()
        for cx, cy in [(x0 + 5, y0 + 5), (x1 - 5, y1 - 5), (x0 + 5, y1 - 5), (x1 - 5, y0 + 5)]:
            r = B.ring(Polygon([(cx - 4, cy - 4), (cx + 4, cy - 4), (cx + 4, cy + 4), (cx - 4, cy + 4)]))
            self.assertTrue(all(-32767 <= v <= 32767 for xy in r for v in xy), (cx, cy))
            self.assertEqual(min(unshift(r)), (round((cx - 4) * B.UNIT), round((cy - 4) * B.UNIT)))

    def test_tiny_bumps_are_straightened(self):
        bumpy = Polygon([(0, 0), (10, 0.2), (20, 0), (20, 10), (0, 10)])
        self.assertEqual(len(B.ring(bumpy)), 4)


class Pack(unittest.TestCase):
    def test_pack_layout_matches_what_the_screen_reads(self):
        data = B.pack([[(0, 0), (8, 0), (8, -4)], []])
        self.assertEqual(struct.unpack_from("<I", data, 0)[0], 2)
        self.assertEqual(struct.unpack_from("<H", data, 4)[0], 3)
        self.assertEqual(struct.unpack_from("<6h", data, 6), (0, 0, 8, 0, 8, -4))
        self.assertEqual(struct.unpack_from("<H", data, 18)[0], 0)  # 모양 없는 건물도 자리를 지킨다
        self.assertEqual(len(data), 20)


class Registry(unittest.TestCase):
    def test_use_and_roof_names_map_to_codes(self):
        self.assertEqual(B.use_code("단독주택"), 1)
        self.assertEqual(B.use_code("공동주택"), 2)
        self.assertEqual(B.use_code("제2종근린생활시설"), 3)
        self.assertEqual(B.use_code("창고시설"), 4)
        self.assertEqual(B.use_code("교육연구시설"), 5)
        self.assertEqual(B.use_code(""), 0)
        self.assertEqual(B.roof_code("(철근)콘크리트"), 1)
        self.assertEqual(B.roof_code("기와"), 2)
        self.assertEqual(B.roof_code("기타지붕"), 0)

    def test_height_prefers_register_value_then_floors(self):
        self.assertEqual(B.info_of({"heit": "12.5", "grndFlrCnt": "2", "mainPurpsCdNm": "공장", "roofCdNm": "슬레이트"}), (125, 4, 3))
        self.assertEqual(B.info_of({"heit": "0", "grndFlrCnt": "3"})[0], 99)      # 3층 × 3.3m (가정)
        self.assertEqual(B.info_of({"heit": "9999", "grndFlrCnt": "1"})[0], 33)   # 잘못 적힌 높이는 버린다
        self.assertEqual(B.info_of({"heit": "", "grndFlrCnt": ""})[0], 0)

    def test_buildings_on_one_parcel_take_the_record_with_closest_area(self):
        big = {"archArea": "400", "heit": "20"}
        small = {"archArea": "30", "heit": "3"}
        self.assertEqual(B.match_records([35.0, 380.0], [big, small]), [small, big])

    def test_without_areas_the_largest_record_is_used_for_all(self):
        main = {"archArea": "0", "totArea": "900"}
        shed = {"archArea": "", "totArea": "20"}
        self.assertEqual(B.match_records([10.0, 50.0], [shed, main]), [main, main])

    def test_pnu_is_built_from_dong_code_and_lot_number(self):
        self.assertEqual(B.pnu_of("27170102", {"platGbCd": "0", "bun": "0002", "ji": "0001"}), "2717010200100020001")
        self.assertEqual(B.pnu_of("27170102", {"platGbCd": "1", "bun": "12", "ji": ""}), "2717010200200120000")

    def test_info_trailer_follows_the_rings(self):
        data = B.pack([[(0, 0), (8, 0), (8, 8)]], [(125, 4, 3)])
        self.assertEqual(data[18:22], b"INFO")
        self.assertEqual(struct.unpack_from("<HBB", data, 22), (125, 4, 3))

    def test_only_apartment_names_are_kept(self):
        self.assertEqual(B.name_of({"mainPurpsCdNm": "공동주택", "bldNm": " 가나아파트 ", "dongNm": "101동"}), "가나아파트")
        self.assertEqual(B.name_of({"mainPurpsCdNm": "공장", "bldNm": "다라산업", "dongNm": ""}), "")  # 사업장 이름은 싣지 않는다
        self.assertEqual(B.name_of({"mainPurpsCdNm": "공동주택", "bldNm": "", "dongNm": "가동"}), "")

    def test_dong_suffix_is_dropped_so_towns_and_complexes_group(self):
        for raw, want in (("월성타운101동", "월성타운"), ("명품빌라 B동", "명품빌라"), ("달성초등학교 3동(동관동)", "달성초등학교"),
                          ("대구의료원(본관)", "대구의료원"), ("대구금호엘에이치천년나무1단지", "대구금호엘에이치천년나무1단지"), ("A동", "")):
            self.assertEqual(B.base_name(raw), want)
        rec = {"mainPurpsCdNm": "공동주택", "bldNm": "삼흥타운104동"}
        self.assertEqual(B.name_of(rec), "삼흥타운")

    def test_only_schools_and_hospitals_among_other_buildings(self):
        self.assertEqual(B.place_of({"mainPurpsCdNm": "교육연구시설", "bldNm": "평리중학교"}), ("평리중학교", "school"))
        self.assertEqual(B.place_of({"mainPurpsCdNm": "의료시설", "bldNm": "강병원 (의료법인 강의료재단)"}), ("강병원", "hospital"))
        self.assertEqual(B.place_of({"mainPurpsCdNm": "교육연구시설", "bldNm": "가나초등학교 교사동"}), ("가나초등학교", "school"))
        self.assertEqual(B.place_of({"mainPurpsCdNm": "교육연구시설", "bldNm": "강당동"}), ("", ""))
        self.assertEqual(B.place_of({"mainPurpsCdNm": "제1종근린생활시설", "bldNm": "가나의원"}), ("", ""))  # 상가 이름은 싣지 않는다
        self.assertEqual(B.place_of({"mainPurpsCdNm": "공장", "bldNm": "다라병원용품"}), ("", ""))

    def test_long_complex_split_by_distance_is_merged_again(self):
        out = B.complexes([("긴타운", x, 0, 9) for x in (0, 200, 400, 600)])  # 가운데에서 250m 넘게 벗어난 동이 따로 묶였다가 다시 합쳐진다
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0][4], 4)

    def test_nearby_buildings_with_one_name_become_one_complex(self):
        out = B.complexes([("가나아파트", 0, 0, 30), ("가나아파트", 100, 0, 45), ("가나아파트", 60, 90, 40), ("다라빌라", 50, 50, 9)])
        self.assertEqual(out, [["가나아파트", 53, 30, 45, 3], ["다라빌라", 50, 50, 9, 1]])  # 자리는 가운데, 높이는 가장 높은 동, 동 많은 단지 먼저

    def test_same_name_far_apart_stays_separate(self):
        out = B.complexes([("평리주택", 0, 0, 9), ("평리주택", 2000, 0, 9)])
        self.assertEqual([c[1] for c in out], [0, 2000])


if __name__ == "__main__":
    unittest.main()

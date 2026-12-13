"""지하철역·지상철·공원·호수·공공시설 자료(scripts/export_places.py) 만들기."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import export_places as P  # noqa: E402
import geo_local as G  # noqa: E402


ROOT = Path(__file__).resolve().parents[1]
GOV, LIB, SMALL, SPORT, ARENA, HALL = ("지방행정기관", "공공도서관", "작은도서관", "생활스포츠시설 > 수영장",
                                        "스포츠서비스업 > 경기장운영업", "창작및예술관련서비스업 > 공연시설운영업")


def lonlat(x, y):
    lon, lat = G.to_lonlat(x, y)
    return float(lon), float(lat)


def node(x, y, **tags):
    lon, lat = lonlat(x, y)
    return {"type": "node", "lon": lon, "lat": lat, "tags": tags}


def way(pts, **tags):
    geom = [dict(zip(("lon", "lat"), lonlat(x, y))) for x, y in pts]
    lons, lats = [g["lon"] for g in geom], [g["lat"] for g in geom]
    return {"type": "way", "geometry": geom, "tags": tags,
            "bounds": {"minlon": min(lons), "maxlon": max(lons), "minlat": min(lats), "maxlat": max(lats)}}


class Stations(unittest.TestCase):
    def test_name_gets_yeok_once(self):
        self.assertEqual(P.station_name("반고개"), "반고개역")
        self.assertEqual(P.station_name(" 서대구역 "), "서대구역")

    def test_line_from_tags(self):
        self.assertEqual(P.station_line({"station": "monorail"}), 3)
        self.assertEqual(P.station_line({"line": "대구 도시철도 2호선"}), 2)
        self.assertEqual(P.station_line({"train": "yes"}), 0)
        self.assertEqual(P.station_line({"subway": "yes"}), -1)  # 호선을 모르면 가까운 노선으로 정하게 -1

    def test_same_name_nearby_is_one_station_with_both_lines(self):
        out = P.merge_stations([("청라언덕역", 2, 100.0, 100.0), ("청라언덕역", 3, 160.0, 120.0), ("남산역", 3, 900.0, 0.0)])
        self.assertEqual(out, [["청라언덕역", [2, 3], 130, 110], ["남산역", [3], 900, 0]])

    def test_same_name_far_apart_stays_two(self):
        out = P.merge_stations([("용산역", 2, 0.0, 0.0), ("용산역", 2, 3000.0, 0.0)])
        self.assertEqual(len(out), 2)


class Places(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(P.place_of({"natural": "water", "water": "lake", "name": "성당못"}), ("성당못", "water"))
        self.assertEqual(P.place_of({"leisure": "park", "name": "두류공원"}), ("두류공원", "park"))
        self.assertEqual(P.place_of({"tourism": "theme_park", "name": "이월드 E World", "name:ko": "이월드"}), ("이월드", "theme"))

    def test_rivers_and_non_place_names_are_left_out(self):
        self.assertIsNone(P.place_of({"natural": "water", "water": "river", "name": "금호강"}))
        self.assertIsNone(P.place_of({"leisure": "park", "name": "테니스장"}))
        self.assertIsNone(P.place_of({"leisure": "park", "name": "무슨 아파트 (예정)"}))
        self.assertIsNone(P.place_of({"shop": "bakery", "name": "무슨빵집"}))  # 가게 이름은 받지 않는다


FAR = 8000.0  # 서구 쪽 원자료 칸(RAW_PARTS main, 가운데에서 ±4km) 밖이자 계산 범위 동쪽 끝(4km) 밖

class Build(unittest.TestCase):
    def setUp(self):
        self.out = P.build({"fetched": "2026-12-10", "elements": [
            way([(-500, 0), (0, 0), (500, 0)], railway="monorail", name="대구 도시철도 3호선"),
            way([(-500, 300), (500, 300)], railway="subway", name="대구 도시철도 2호선"),
            way([(-500, 600), (500, 600)], railway="rail", name="경부선"),
            way([(-500, 900), (500, 900)], railway="rail", tunnel="yes"),
            node(0, 10, railway="station", name="만평", station="monorail"),
            node(0, 310, railway="station", name="두류", subway="yes"),
            node(FAR, 0, railway="station", name="먼역", station="monorail"),
            way([(1000, 1000), (1200, 1000), (1200, 1200), (1000, 1200), (1000, 1000)], natural="water", water="lake", name="성당못"),
            way([(-1000, -1000), (-900, -1000), (-900, -900), (-1000, -1000)], leisure="park", name="두류공원"),
            way([(FAR, FAR), (FAR + 50, FAR), (FAR + 50, FAR + 50), (FAR, FAR)], leisure="park", name="먼공원"),
        ]})

    def test_only_above_ground_lines_are_drawn(self):
        self.assertEqual(sorted((r["line"], r["up"]) for r in self.out["rails"]), [(0, 0), (3, 1)])

    def test_stations_in_range_with_nearest_line_when_unknown(self):
        self.assertEqual([s[:2] for s in self.out["stations"]], [["두류역", [2]], ["만평역", [3]]])

    def test_places_in_range_and_lake_outline(self):
        self.assertEqual([(p[0], p[1]) for p in self.out["places"]], [("두류공원", "park"), ("성당못", "water")])
        self.assertEqual(len(self.out["lakes"]), 1)
        xs, ys = self.out["lakes"][0][0::2], self.out["lakes"][0][1::2]
        self.assertTrue(all(995 <= x <= 1205 for x in xs) and all(995 <= y <= 1205 for y in ys))

    def test_label_names_the_source(self):
        self.assertIn("OpenStreetMap", self.out["label"])


def kind(title, category):
    hit = P.public_kind(title, category)
    return hit and hit[0]


def item(title, category, x, y, parcel="", road=""):
    lon, lat = lonlat(x, y)
    return {"id": title, "title": title, "category": category, "lon": lon, "lat": lat, "parcel": parcel, "road": road}


class PublicKind(unittest.TestCase):
    def test_offices_libraries_sports_welfare(self):
        self.assertEqual(kind("서구청", "지방행정기관 > 구청"), "gov")
        self.assertEqual(kind("평리1동행정복지센터", "지방행정기관 > 동행정복지센터"), "gov")
        self.assertEqual(kind("이현지구대", "중앙행정기관 > 경찰청 > 지구대"), "gov")
        self.assertEqual(kind("서구보건소", "공중보건의료업"), "gov")
        self.assertEqual(kind("국민연금공단서대구지사", "공공기관"), "agency")
        self.assertEqual(kind("비산도서관", LIB), "library")
        self.assertEqual(kind("대구향토역사관", "공립박물관"), "culture")
        self.assertEqual(kind("두류수영장", SPORT), "sports")
        self.assertEqual(kind("서구노인복지관", "비거주복지시설운영업 > 기타비거주복지서비스업 > 노인복지관"), "welfare")

    def test_library_filed_under_offices_is_a_library(self):
        self.assertEqual(kind("서구영어도서관", GOV), "library")

    def test_categories_not_listed_are_left_out(self):
        for title, cat in [("무슨초등학교도서관", "학교도서관"), ("무슨독서실", "기타도서관 > 독서실/스터디카페"),
                           ("무슨민방위대피소", "중앙행정기관 > 민방위대피소"), ("무슨초등학교체육관", "중앙행정기관 > 교육부"),
                           ("서대구지사", "공공기관 > 준정부기관 > 위탁집행형준정부기관"), ("무슨빵집", "제과점")]:
            self.assertIsNone(kind(title, cat), title)

    def test_mixed_categories_keep_public_names_only(self):
        self.assertEqual(kind("서구국민체육센터", ARENA), "sports")
        self.assertIsNone(kind("서대구골프클럽", ARENA))
        self.assertIsNone(kind("파라다이스골프연습장", ARENA))
        self.assertEqual(kind("대구광역시서구문화회관", HALL), "culture")
        self.assertIsNone(kind("한국SGI남산문화회관", HALL))  # 단체 회관
        self.assertEqual(kind("평리3동작은도서관", SMALL), "library")
        self.assertIsNone(kind("무슨아파트작은도서관", SMALL))
        self.assertIsNone(kind("무슨교회작은도서관", SMALL))

    def test_dong_offices_come_only_from_their_own_category(self):
        # 묶음 분류에는 옛 이름·오타('행복복지센터')가 섞여 있어 그쪽 것은 싣지 않는다
        self.assertIsNone(kind("비산7동행복복지센터", GOV))
        self.assertIsNone(kind("대명10동주민센터", GOV))

    def test_odor_facility_names_are_never_listed(self):
        # 주민 화면에는 냄새 시설·산단 이름을 싣지 않는다(공공 체육시설·우체국 이름에 들어 있어도)
        for title, cat in [("환경자원사업소축구장", "생활스포츠시설 > 축구장"), ("북부하수처리장축구장", "생활스포츠시설 > 축구장"),
                           ("대구환경자원사업소대구광역시다스크골프장", ARENA), ("대구염색공단우편취급국", "중앙행정기관 > 우정사업본부 > 우체국"),
                           ("대구환경공단서부사업소", "공공기관"), ("무슨음식물처리시설", "공공기관"), ("무슨소각장", GOV), ("무슨위생매립장", GOV),
                           ("한국산업단지공단대구지역본부", "공공기관")]:
            self.assertIsNone(kind(title, cat), title)

    def test_shelters_and_non_places_are_never_listed(self):
        for title in ["무슨청소년쉼터", "여성긴급전화1366대구센터", "대구해바라기센터", "무슨모자가족복지시설"]:
            self.assertIsNone(kind(title, "비거주복지시설운영업 > 기타비거주복지서비스업 > 사회복지관"), title)
        for title in ["서구청어린이집", "서구청주차장", "서구청입구", "대구문화예술회관안내센터", "한전MCS(주)대구지사"]:
            self.assertIsNone(kind(title, "공공기관"), title)

    def test_name_is_cleaned_only_a_little(self):
        self.assertEqual(P.public_name("(대구)서구청\n"), "서구청")
        self.assertEqual(P.public_name("성서국민체육센타"), "성서국민체육센터")
        self.assertEqual(P.public_name("소상공인시장진흥공단(대구)남부센터"), "소상공인시장진흥공단(대구)남부센터")


class PublicMerge(unittest.TestCase):
    def test_same_name_nearby_is_one_place(self):
        out = P.merge_public([("비산도서관", "library", 16, 100.0, 100.0), ("비산도서관", "library", 17, 130.0, 90.0)])
        self.assertEqual(out, [["비산도서관", "library", 100, 100]])

    def test_longer_name_of_the_same_spot_folds_into_the_short_one(self):
        out = P.merge_public([("대구광역시서구청", "gov", 0, 0.0, 0.0), ("서구청", "gov", 2, 30.0, 20.0), ("서구청", "gov", 2, 20.0, 10.0)])
        self.assertEqual(out, [["서구청", "gov", 0, 0]])  # 이름은 짧은 것, 자리는 규칙이 가장 앞선 것(구청 분류)

    def test_facility_inside_another_stays_separate(self):
        out = P.merge_public([("서재문화체육센터", "sports", 30, 0.0, 0.0), ("서재문화체육센터수영장", "sports", 29, 10.0, 0.0)])
        self.assertEqual([r[0] for r in out], ["서재문화체육센터", "서재문화체육센터수영장"])

    def test_different_names_next_to_each_other_stay_separate(self):
        out = P.merge_public([("서구청", "gov", 0, 0.0, 0.0), ("서구보건소", "gov", 14, 5.0, 50.0)])
        self.assertEqual(len(out), 2)

    def test_same_name_far_apart_gets_the_dong_name(self):
        out = P.merge_public([("한국도로공사", "agency", 15, 0.0, 0.0, "상리동"), ("한국도로공사", "agency", 15, 3000.0, 0.0, "서변동")])
        self.assertEqual([r[0] for r in out], ["한국도로공사 (상리동)", "한국도로공사 (서변동)"])

    def test_area_from_address(self):
        self.assertEqual(P.area_of("대구광역시 서구 상리동 246-5", ""), "상리동")
        self.assertEqual(P.area_of("", "대구광역시 북구 서변남로 121"), "서변남로")
        self.assertEqual(P.area_of("", ""), "")


class PublicBuild(unittest.TestCase):
    def test_in_range_filtered_and_merged(self):
        out = P.build_public({"items": [
            item("서구청", "지방행정기관 > 구청", 1000, -300), item("대구광역시서구청", GOV, 1010, -310),
            item("비산도서관", LIB, 2400, -700), item("환경자원사업소축구장", "생활스포츠시설 > 축구장", -2000, 2000),
            item("먼도서관", LIB, FAR, 0), item("무슨독서실", "기타도서관 > 독서실/스터디카페", 0, 0),
        ]})
        self.assertEqual([(r[0], r[1]) for r in out], [("서구청", "gov"), ("비산도서관", "library")])
        self.assertTrue(all(abs(r[2] - x) <= 2 and abs(r[3] - y) <= 2 for r, (x, y) in zip(out, [(1000, -300), (2400, -700)])))


class PublicData(unittest.TestCase):
    """만들어 둔 화면 자료(prototype/data/places.json)가 약속을 지키는지."""

    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT / "prototype" / "data" / "places.json").read_text(encoding="utf-8"))
        cls.pub = cls.data.get("public", [])

    def test_public_places_are_there_with_source_and_date(self):
        self.assertGreater(len(self.pub), 200)
        self.assertIn("브이월드", self.data["publicLabel"])
        # 원자료 칸(geo_local.RAW_PARTS)을 다른 날 받았으면 칸 이름과 날짜를 함께 적는다(예: "2026-12-11, 다사읍 쪽 2026-12-12, 북쪽 2026-12-13")
        self.assertRegex(self.data["publicFetched"], r"^\d{4}-\d{2}-\d{2}(, [^,\d]+ \d{4}-\d{2}-\d{2})*$")

    def test_kinds_and_range(self):
        for name, k, x, y in self.pub:
            self.assertIn(k, {"gov", "agency", "library", "culture", "sports", "welfare"}, name)
            self.assertTrue(G.inside(x, y, pad=1), name)  # 계산 범위(2026-12-13 넓힘) 안

    def test_no_odor_facility_or_shelter_names(self):
        bad = [r[0] for r in self.pub if P.ODOR_NAME.search(r[0]) or P.SHELTER_NAME.search(r[0])]
        self.assertEqual(bad, [])

    def test_names_are_unique(self):
        names = [r[0] for r in self.pub]
        self.assertEqual(len(names), len(set(names)))

    def test_seogu_offices_are_all_there(self):
        names = {r[0] for r in self.pub}
        self.assertIn("서구청", names)
        dongs = ["내당1동", "내당2.3동", "내당4동", "비산1동", "비산2.3동", "비산4동", "비산5동", "비산6동", "비산7동", "상중이동", "원대동",
                 "평리1동", "평리2동", "평리3동", "평리4동", "평리5동", "평리6동"]  # 서구 행정동 17곳
        for d in dongs:
            self.assertTrue(any(n.startswith(d + "행정복지센터") for n in names), d)

    def test_old_layers_are_untouched_keys(self):
        for key in ("label", "fetched", "rails", "stations", "places", "lakes"):
            self.assertIn(key, self.data)
        self.assertFalse({p[1] for p in self.data["places"]} & {"gov", "agency", "library", "culture", "sports", "welfare"})  # 지도 이름표에는 싣지 않는다


if __name__ == "__main__":
    unittest.main()

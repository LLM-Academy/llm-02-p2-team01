"""3D 지도에서 동을 고르는 모든 길이 같은 함수(flyZone)로 그 동에 날아가는지 본다(화면 코드의 약속 확인).

실행: .venv/bin/python -m unittest discover -s tests
"""
import re
import unittest
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "prototype" / "index.html").read_text(encoding="utf-8")


FIND = (Path(__file__).resolve().parents[1] / "prototype" / "find.js").read_text(encoding="utf-8")


def body(name: str) -> str:
    """function name(...) { ... } 의 몸통(다음 function 선언 전까지)."""
    i = HTML.index(f"function {name}(")
    return HTML[i:HTML.index("\nfunction ", i + 1)]


def find_body(name: str) -> str:
    """find.js(createFind 안)의 함수 몸통."""
    i = FIND.index(f"  function {name}(")
    return FIND[i:FIND.index("\n  }\n", i)]


class HomeScheduleTest(unittest.TestCase):
    def test_login_always_shows_home_schedule(self):
        """로그인하면 어느 동을 보고 있어도 우리 집 시간표가 나온다."""
        # 우리 집(state.me)이 있으면 그 자리의 예보로 시간표 그래프를 그린다. 그래프 칸 단계는 어떻게 정했는지(meHow)에 따라 바꾸지 않는다
        src = body("renderSchedule")
        line = next(l for l in src.splitlines() if "lvls.push" in l or "mapFrame(k, i, new Set())" in l)
        self.assertIn("state.me ? mapFrame(k, i, new Set())[cellOf(state.me.x, state.me.y)]", src)
        self.assertNotIn("meHow", line)

    def test_life_guide_follows_viewed_place(self):
        """생활 안내는 위 요약 칸이 보고 있는 곳을 따른다: 우리 집을 볼 때만 생활 코치 답, 내 위치·찍은 곳·고른 동은 그 동 예보(2026-12-16 결정)."""
        src = body("renderSchedule")
        self.assertIn('const atHome = ACC.logged && state.meHow === "home" && !pickedDong();', src)
        self.assertIn("const plan = atHome ? (COACH || homePlan())", src)

    def test_life_guide_says_something_different_per_level(self):
        """킁이 말은 1~5단계마다 다르다. 마스크는 4단계부터만 말한다(backend/coach.py action_of)."""
        says = re.findall(r'^    \["([^"]+)", "([^"]+)"\]', body("coachLine"), flags=re.M)
        self.assertEqual((len(says), len({t for t, _ in says})), (5, 5))
        self.assertEqual(["마스크" in t + s for t, s in says], [False, False, False, True, True])
        self.assertNotIn("이렇게 하세요", HTML)

    def test_home_zone_falls_back_to_server_zone(self):
        """우리 집 좌표가 동 경계 틈에 걸려도 서버가 준 동 번호로 우리 집 동을 찾는다."""
        self.assertIn("const homeZone = h =>", HTML)
        self.assertIn("zone: home.zone_id || null", body("loadAccount"))


class FlyToZone(unittest.TestCase):
    def test_choosing_a_zone_flies_to_it(self):
        self.assertIn("if (fly && state.focus) flyZone(id);", body("selectZone"))

    def test_closing_search_drops_late_results(self):
        # 고른 뒤나 칸을 벗어난 뒤에 늦게 온 주소 찾기 결과가 목록을 다시 열면 안 된다
        self.assertIn("clearTimeout(findTimer); findSeq++;", find_body("closeFind"))
        self.assertIn("closeFind();", find_body("goFind"))
        self.assertIn('findIn.addEventListener("blur", closeFind);', FIND)

    def test_search_goes_through_select_zone(self):
        self.assertIn("onZone(o.id)", find_body("goFind"))
        self.assertIn("onZone: id => { state.focus = false; selectZone(id); }", HTML)
        self.assertNotIn("flyTo(", find_body("goFind"))

    def test_time_bar_flies_to_the_shown_place(self):
        self.assertIn("update(); flyHere(); };", HTML)
        self.assertEqual(len(re.findall(r"flyHere\(\)", HTML)), 4)  # 선언 + 막대 + 그래프 끌기 + 앞뒤 단추

    def test_outer_screens_use_the_same_flight(self):
        self.assertIn("if (focus) flyZone(zone);", HTML)

    def test_one_distance_for_every_path(self):
        """어느 길로 고르든, 지금 얼마나 확대했든 같은 거리(ZONE_R)로 그 동 가운데에 내려앉는다."""
        self.assertEqual(HTML.count("r: ZONE_R"), 1)
        self.assertIn("flyTo({ ...c, r: ZONE_R, target: new THREE.Vector3(x, zAt(x, y), -y) }, ms, hop);", body("flyZone"))

    def test_first_load_does_not_move_the_camera(self):
        self.assertIn("selectZone(START_DONG, false)", HTML)

    def test_clicking_a_zone_on_the_map_flies_to_it(self):
        """지도에서 동(땅·건물)을 직접 눌러도 그 동 가운데로 날아간다(2026-12-16 결정)."""
        self.assertIn("{ state.focus = false; selectZone(z.id); }", HTML)
        self.assertNotIn("selectZone(z.id, false)", HTML)


class ZoneHopTest(unittest.TestCase):
    """동으로 날아갈 때 멀리 떨어진 동이면 위로 솟았다가 내려앉는다(flyZone·stepCamera 의 식을 그대로 옮겨 계산)."""

    @staticmethod
    def num(name: str) -> float:
        return float(re.search(rf"\b{name} = ([\d.]+)", HTML).group(1))

    def hop(self, r: float, d: float, zone_r: float = 3000.0, max_d: float = 50000.0) -> float:
        top = min(max_d, d * self.num("HOP_K"))
        return max(0.0, top - (r + zone_r) / 2)

    def test_formula_in_page(self):
        f = body("flyZone")
        self.assertIn("const top = Math.min(controls.maxDistance, d * HOP_K), hop = FLY_MS < 10 ? 0 : Math.max(0, top - (c.r + ZONE_R) / 2);", f)
        self.assertIn("const up = camAnim.hop * Math.sin(Math.PI * e);", body("stepCamera"))

    def test_zoomed_in_and_far_rises(self):
        """확대해 둔 채 6km 떨어진 동을 누르면 가는 길 가운데에서 더 멀리 솟는다."""
        self.assertGreater(self.hop(r=1000, d=6000), 1000)

    def test_zoomed_out_does_not_rise(self):
        """이미 멀리서 보고 있으면(카메라 거리 9km) 솟지 않고 곧장 내려앉는다."""
        self.assertEqual(self.hop(r=9000, d=3000), 0.0)

    def test_near_zone_does_not_rise(self):
        """옆 동(800m)으로 옮길 때는 솟지 않는다."""
        self.assertEqual(self.hop(r=3000, d=800), 0.0)

    def test_reduced_motion_jumps(self):
        """'움직임 줄이기'를 켠 기기는 솟지도 늘어나지도 않고 바로 옮긴다."""
        f = body("flyZone")
        self.assertIn("hop = FLY_MS < 10 ? 0 :", f)
        self.assertIn("const ms = FLY_MS < 10 ? FLY_MS :", f)

    def test_longer_flight_has_a_cap(self):
        self.assertLessEqual(self.num("ZONE_MS_MAX"), 1000)


class PublicPlaceSearchTest(unittest.TestCase):
    """공공시설은 장소 찾기에만 넣는다(지도 이름표에는 달지 않는다)."""

    def test_public_places_are_in_the_search_index(self):
        self.assertIn("(PL.public || []).forEach(([n, k, x, y]) => out.push({ n, k, x, y,", FIND)

    def test_every_public_kind_has_a_word_and_an_order(self):
        word = FIND[FIND.index("const KIND_WORD = {"):FIND.index("const KIND_RANK = {")]
        rank = FIND[FIND.index("const KIND_RANK = {"):FIND.index("const KIND_ALIAS = {")]
        for k in ("gov", "agency", "library", "culture", "sports", "welfare"):
            self.assertIn(f"{k}: ", word, k)
            self.assertIn(f"{k}: ", rank, k)

    def test_dong_office_is_found_by_its_old_names(self):
        self.assertIn('const OLD_OFFICE = ["주민센터", "동사무소"];', FIND)
        self.assertIn('o.key = norm(o.n) + (o.alt ? "|" + o.alt.join("|") : "");', FIND)

    def test_public_places_get_no_map_label(self):
        load = body("loadPlaces")
        self.assertNotIn("PL.public", load[load.index("plcPts ="):load.index("finder.reset()")])

    def test_source_is_shown(self):
        self.assertIn('<span id="publicSrc" hidden></span>', HTML)
        self.assertIn("${PL.publicLabel}예요(${PL.publicFetched} 기준)", body("loadPlaces"))


class LevelTest(unittest.TestCase):
    def test_report_raise_is_not_added_twice(self):
        """서버 예보 단계에는 제보 반영이 이미 들어 있다. 화면이 또 올리면 큰 숫자와 막대가 달라진다."""
        self.assertNotIn("bump(", body("update"))


class IntroFlyTest(unittest.TestCase):
    """첫 접속 날아 들어가기: 도착한 화면에 하늘이 정한 비율만큼 보이고, 전보다 확대 단추 한 번만큼 더 가깝다."""

    @staticmethod
    def num(pattern: str) -> float:
        return float(re.search(pattern, HTML).group(1))

    def test_sky_takes_the_set_share_of_the_screen(self):
        """지평선이 화면 위에서 INTRO_SKY 자리에 온다(하늘 칠하기 paintSky 와 같은 식으로 되짚어 본다)."""
        import math
        sky, fov = self.num(r"INTRO_SKY = ([\d.]+)"), self.num(r"new THREE\.PerspectiveCamera\(([\d.]+),")
        self.assertEqual(sky, 0.15)
        self.assertIn("Math.PI / 2 - Math.atan((1 - 2 * INTRO_SKY) * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)))", HTML)
        half = math.tan(math.radians(fov / 2))
        down = math.atan((1 - 2 * sky) * half)          # 화면 코드의 식: 내려다보는 각도
        self.assertAlmostEqual((1 - math.tan(down) / half) / 2, sky, places=9)  # paintSky 의 식: 지평선이 화면 위에서 몇 할인지
        self.assertAlmostEqual(math.degrees(down), 16.17, places=2)

    def test_tilt_stays_inside_the_hand_limit(self):
        """그 각도가 손으로 기울일 수 있는 한계 안이다. 넘으면 카메라가 한계에서 멈춰 하늘 비율이 달라진다."""
        import math
        sky, fov = self.num(r"INTRO_SKY = ([\d.]+)"), self.num(r"new THREE\.PerspectiveCamera\(([\d.]+),")
        # 둘레 산 자료가 있으면 더 눕힐 수 있다(OUTER ? 둘레 : 기본). 둘 가운데 작은 한계 안이어야 한다
        m = re.search(r"controls\.maxPolarAngle = (?:OUTER \? ([\d.]+) : )?([\d.]+)", HTML)
        limit = min(float(v) for v in m.groups() if v)
        phi = math.pi / 2 - math.atan((1 - 2 * sky) * math.tan(math.radians(fov / 2)))
        self.assertLessEqual(phi, limit)
        self.assertIn("Math.min(controls.maxPolarAngle,", HTML)

    def test_goes_one_zoom_step_closer(self):
        """거리는 전 거리에 확대 단추 한 번과 같은 배율을 곱한다."""
        self.assertEqual(self.num(r"INTRO_ZOOM = ([\d.]+)"), self.num(r'getElementById\("zoomIn"\)\.onclick = \(\) => zoomBy\(([\d.]+)\)'))
        self.assertIn("THREE.MathUtils.clamp(fitR * 0.45, 2500, 4500) * INTRO_ZOOM, phi: introPhi()", body("introFly"))


if __name__ == "__main__":
    unittest.main()

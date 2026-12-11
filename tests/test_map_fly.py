"""3D 지도에서 동을 고르는 모든 길이 같은 함수(flyZone)로 그 동에 날아가는지 본다(화면 코드의 약속 확인).

실행: .venv/bin/python -m unittest discover -s tests
"""
import re
import unittest
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "prototype" / "index.html").read_text(encoding="utf-8")


def body(name: str) -> str:
    """function name(...) { ... } 의 몸통(다음 function 선언 전까지)."""
    i = HTML.index(f"function {name}(")
    return HTML[i:HTML.index("\nfunction ", i + 1)]


class HomeScheduleTest(unittest.TestCase):
    def test_login_always_shows_home_schedule(self):
        """로그인하면 어느 동을 보고 있어도 우리 집 시간표가 나온다."""
        self.assertIn("if (ACC.logged) {", body("renderSchedule"))
        self.assertNotIn("meHow", body("renderSchedule"))


class FlyToZone(unittest.TestCase):
    def test_choosing_a_zone_flies_to_it(self):
        self.assertIn("if (fly && state.focus) flyZone(id);", body("selectZone"))

    def test_closing_search_drops_late_results(self):
        # 고른 뒤나 칸을 벗어난 뒤에 늦게 온 주소 찾기 결과가 목록을 다시 열면 안 된다
        self.assertIn("clearTimeout(findTimer); findSeq++;", body("closeFind"))
        self.assertIn("closeFind();", body("goFind"))
        self.assertIn('findIn.addEventListener("blur", closeFind);', HTML)

    def test_search_goes_through_select_zone(self):
        self.assertIn("selectZone(o.id)", body("goFind"))
        self.assertNotIn("flyTo(", body("goFind"))

    def test_time_bar_flies_to_the_shown_place(self):
        self.assertIn("update(); flyHere(); };", HTML)
        self.assertEqual(len(re.findall(r"flyHere\(\)", HTML)), 3)  # 선언 + 막대 + 앞뒤 단추

    def test_outer_screens_use_the_same_flight(self):
        self.assertIn("if (focus) flyZone(zone);", HTML)

    def test_one_distance_and_speed_for_every_path(self):
        self.assertEqual(HTML.count("r: ZONE_R"), 1)
        self.assertIn("r: ZONE_R, target: new THREE.Vector3(x, zAt(x, y), -y) }, FLY_MS);", body("flyZone"))

    def test_first_load_and_clicking_the_map_itself_do_not_move_the_camera(self):
        self.assertIn("selectZone(START_DONG, false)", HTML)
        self.assertIn("selectZone(z.id, false)", HTML)


class LevelTest(unittest.TestCase):
    def test_report_raise_is_not_added_twice(self):
        """서버 예보 단계에는 제보 반영이 이미 들어 있다. 화면이 또 올리면 큰 숫자와 막대가 달라진다."""
        self.assertNotIn("bump(", body("update"))


if __name__ == "__main__":
    unittest.main()

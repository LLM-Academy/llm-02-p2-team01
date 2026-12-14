"""구청 화면에 끼운 3D 지도(prototype/index.html, ?embed&officer)의 처음 화면을 본다(2026-12-14 이찬영 확인).

- 보는 각도는 지도 처음 방향(기울기·방위) 그대로이고, 동 구역이 모두 들어오는 거리에서 확대 단추 한 번(0.6)만큼 더 가까이 본다.
  이찬영이 보낸 화면(초점 단추를 누르고 + 를 한 번 누른 화면)과 같다.
- 구청 지도는 냄새 쪽으로 날아 들어가지 않는다. 초점 단추도 이 화면으로 돌아온다.
- 리포트 그림(sumgil-snap)은 전처럼 동 전체가 들어오는 거리에서 찍는다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import re
import unittest
from pathlib import Path

MAP = (Path(__file__).resolve().parents[1] / "prototype" / "index.html").read_text(encoding="utf-8")


def body(name: str) -> str:
    m = re.search(rf"^function {name}\(.*?^\}}", MAP, flags=re.S | re.M)
    assert m, name
    return m.group(0)


class OfficerHomeViewTest(unittest.TestCase):
    def test_officer_home_is_one_zoom_in_from_fit_all(self):
        self.assertIn("const HOME_ZOOM = IS_OFFICER ? 0.6 : 1;", MAP)
        self.assertIn('document.getElementById("zoomIn").onclick = () => zoomBy(0.6);', MAP)  # + 단추 한 번과 같은 배율
        fit = body("fitZones")
        self.assertTrue(fit.startswith("function fitZones(k = HOME_ZOOM) {"))
        self.assertIn("fits(hi * k); fitR = hi;", fit)  # fitR 은 동 전체가 들어오는 거리 그대로

    def test_view_direction_stays_the_first_direction(self):
        # 보는 각도: 처음 카메라 방향(기울기 약 54°, 방위 약 23°)을 그대로 쓴다. 구청 지도만 따로 돌리지 않는다
        self.assertIn("camera.position.set(VIEW * 0.3, VIEW * 0.55, VIEW * 0.7);", MAP)
        self.assertNotRegex(MAP, r"IS_OFFICER[^\n]*camera\.position\.set")

    def test_officer_map_does_not_fly_in(self):
        self.assertIn("|| IS_OFFICER) return;", body("introFly"))

    def test_report_snapshot_keeps_fit_all_distance(self):
        snap = MAP[MAP.index('e.data.type !== "sumgil-snap"'):]
        snap = snap[:snap.index("setTimeout(")]
        self.assertIn("resize(); fitZones(1); update();", snap)


if __name__ == "__main__":
    unittest.main()

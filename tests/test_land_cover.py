"""녹지 색: 도시계획 녹지지역 대신 ESA WorldCover 2021 토지피복의 숲·덤불·풀밭을 쓰는지 본다(scripts/land_cover.py).

녹지지역은 산·강변을 넓게 덮는 구역이라 매립장 맨흙·금호강 둔치·논밭·경기장까지 풀색이었다.
위성 사진과 견주면 풀빛이 아닌데 녹지 색인 1ha 넘는 덩어리가 9.8㎢였고, WorldCover 로 바꾸면 3.0㎢다(2026-12-16).
"""
import json
import sys
import unittest
from pathlib import Path

import numpy as np
import shapely
import shapely.geometry as sg
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import land_cover as L  # noqa: E402

LAYERS = ROOT / "prototype" / "data" / "layers.js"


def load_js(p):
    t = p.read_text(encoding="utf-8")
    return json.loads(t[t.index("{"):t.rindex("}") + 1])


class TileTest(unittest.TestCase):
    def test_tile_names(self):
        """3°×3° 타일 이름은 남서쪽 모서리다. 둘레 지도 네모는 북위 36° 를 조금 넘어 두 타일이 든다."""
        self.assertEqual(L.tiles(128.39, 35.74, 128.71, 35.99), ["N33E126"])
        self.assertEqual(L.tiles(128.39, 35.74, 128.71, 36.01), ["N33E126", "N36E126"])


@unittest.skipUnless(L.RAW.exists(), "토지피복 원자료가 없어 건너뛴다")
class RawTest(unittest.TestCase):
    def test_raw_covers_context_box(self):
        """원자료가 둘레 지도 28km 네모를 빈칸 없이 덮는다(받은 네모 밖은 0)."""
        h = 14000.0
        c = np.linspace(-h, h, 120)
        x, y = np.meshgrid(c, c)
        self.assertTrue((L.classes_at(x, y) > 0).all())
        self.assertTrue((L.classes_at(np.array([0.0]), np.array([40000.0])) == 0).all())

    def test_green_mask_only_removes_specks(self):
        """다수결로 바뀌는 점은 3% 아래다(얼룩만 지운다)."""
        A, _ = L.load()
        self.assertLess((L.green_mask() != np.isin(A, L.GREEN)).mean(), 0.03)


@unittest.skipUnless(L.RAW.exists() and LAYERS.exists(), "지도 자료가 없어 건너뛴다")
class LayersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.Ly = load_js(LAYERS)
        polys = []
        for rings in cls.Ly["green"]:
            rr = [np.reshape(r, (-1, 2)) for r in rings]
            polys.append(sg.Polygon(rr[0], [h for h in rr[1:] if len(h) >= 3]).buffer(0))
        cls.green = unary_union(polys)

    def test_green_follows_land_cover(self):
        """지도 녹지 안 점은 90% 넘게 숲·덤불·풀밭이고, 녹지 밖 점은 15% 아래만 숲·덤불·풀밭이다."""
        x0, y0, x1, y1 = self.green.bounds
        rng = np.random.default_rng(7)
        x, y = rng.uniform(x0, x1, 6000), rng.uniform(y0, y1, 6000)
        inside = shapely.contains_xy(self.green, x, y)
        g = L.green_at(x, y)
        self.assertGreater(g[inside].mean(), 0.9)
        self.assertLess(g[~inside].mean(), 0.15)

    def test_source_label(self):
        """출처 글에 ESA WorldCover(CC BY 4.0)를 적고, 용도지역 녹지지역은 더 쓰지 않는다."""
        label = self.Ly["meta"]["label"]
        self.assertIn("ESA WorldCover", label)
        self.assertIn("CC BY 4.0", label)
        self.assertNotIn("용도지역", label)


class ScriptTest(unittest.TestCase):
    def test_screen_credits_worldcover(self):
        """화면 출처 글에 ESA WorldCover(CC BY 4.0)를 적고, 녹지지역 설명은 지운다."""
        html = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")
        self.assertGreaterEqual(html.count("ESA WorldCover"), 2)  # 3D 바닥 출처와 둘레 지도 출처
        self.assertIn("CC BY 4.0", html)
        self.assertNotIn("녹지지역은 도시계획으로 정한 구역", html)

    def test_context_uses_land_cover(self):
        """둘레 지도 그림도 같은 토지피복을 쓴다(녹지지역·공원·산 높이로 칠하지 않는다)."""
        src = (ROOT / "scripts" / "export_context.py").read_text(encoding="utf-8")
        self.assertIn("land_cover.green_at", src)
        self.assertNotIn("green_zone.json", src)
        self.assertNotIn("HILL_M", src)


if __name__ == "__main__":
    unittest.main()

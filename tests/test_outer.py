"""지도 둘레(이웃 동 건물·산 높이) 테스트: scripts/export_outer.py, scripts/fetch_outer_buildings.py, prototype/index.html.

실행: .venv/bin/python -m unittest discover -s tests
outer.bin 이 없는 컴퓨터에서는 파일 검사만 건너뛴다.
"""
import struct
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import export_outer as E  # noqa: E402
import fetch_outer_buildings as F  # noqa: E402
import geo_local as G  # noqa: E402

BIN = ROOT / "prototype" / "data" / "outer.bin"
HTML = "\n".join((ROOT / "prototype" / f).read_text(encoding="utf-8") for f in ("index.html", "index.css"))


PARK_FLAGS = []  # read_bin 이 채운다: 건물마다 산단 안인지


def read_bin():
    b = BIN.read_bytes(); PARK_FLAGS.clear()
    assert b[:4] == b"OUTR" and struct.unpack_from("<I", b, 4)[0] == E.VERSION
    o, grids = 8, []
    for _ in range(2):
        n, step, half = struct.unpack_from("<Hff", b, o)
        grids.append((n, step, half, np.frombuffer(b, "<i2", n * n, o + 10) / E.H_UNIT))  # 상대 높이 m
        o += 10 + n * n * 2
    nb, = struct.unpack_from("<I", b, o); o += 4
    blds = []
    for _ in range(nb):
        h, k = struct.unpack_from("<HH", b, o); o += 4
        PARK_FLAGS.append(bool(k & E.PARK_BIT)); k &= E.PARK_BIT - 1
        blds.append((h / 10, np.frombuffer(b, "<i2", 2 * k, o).reshape(-1, 2) / E.UNIT)); o += 4 * k
    return grids, blds, o == len(b)


class Heights(unittest.TestCase):
    def test_height_from_field_then_floors_then_assumed(self):
        self.assertEqual(E.height_of({"height": "24.5", "grnd_flr": "3"}), 24.5)
        self.assertAlmostEqual(E.height_of({"height": "0", "grnd_flr": "5"}), 5 * 3.3)
        self.assertAlmostEqual(E.height_of({"height": "", "grnd_flr": "0"}), 2 * 3.3)  # 층수도 없으면 2층(가정)
        self.assertAlmostEqual(E.height_of({"height": "999", "grnd_flr": "2"}), 2 * 3.3)  # 잘못 적힌 높이는 쓰지 않는다


class Cells(unittest.TestCase):
    def test_cells_skip_the_calculation_range(self):
        X0, Y0, X1, Y1 = G.box()
        for x, y in F.cells():
            inside = X0 <= x and x + F.CELL <= X1 and Y0 <= y and y + F.CELL <= Y1
            self.assertFalse(inside, (x, y))
            self.assertTrue(-F.HALF <= x < F.HALF and -F.HALF <= y < F.HALF)

    def test_cells_cover_the_whole_square_outside_the_range(self):
        # 이름표 동만 받으면 그 밖의 동에서 건물이 뚝 끊겨 보인다. 28km 네모에서 계산 범위 안에 다 드는 칸만 빼고 모두 받는다
        X0, Y0, X1, Y1 = G.box()
        n = int(2 * F.HALF / F.CELL)
        inside = sum(X0 <= -F.HALF + i * F.CELL and -F.HALF + (i + 1) * F.CELL <= X1 and Y0 <= -F.HALF + j * F.CELL and -F.HALF + (j + 1) * F.CELL <= Y1
                     for i in range(n) for j in range(n))
        self.assertEqual(len(F.cells()), n * n - inside)
        self.assertLess(len(F.cells(F.labelled_area())), len(F.cells()))  # 도형을 주면 거기 닿는 칸만


@unittest.skipUnless(BIN.exists(), "outer.bin 이 없어 건너뛴다")
class OuterFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grids, cls.blds, cls.whole = read_bin()

    def test_file_reads_to_the_end(self):
        self.assertTrue(self.whole)
        self.assertGreater(len(self.blds), 100000)  # 28km 네모 전체(이름표 동만 넣던 때는 5만 동)

    def test_buildings_are_outside_the_calculation_range_and_inside_the_square(self):
        import shapely.geometry as sg
        dom = sg.box(*G.box()).buffer(-1)  # 파일은 0.5m 칸으로 반올림해 경계에 붙은 꼭짓점이 1m 안으로 들 수 있다
        for h, ring in self.blds[::50]:
            cx, cy = ring.mean(0)
            self.assertLess(sg.Polygon(ring).intersection(dom).area, 1.0, (cx, cy))  # 네모 안 부분은 안쪽 건물 자료가 맡는다
            self.assertTrue(abs(cx) < F.HALF + 100 and abs(cy) < F.HALF + 100)
            self.assertGreaterEqual(len(ring), 3)
            self.assertGreater(h, 0)

    def test_ground_grids_cover_the_map_square_and_far_mountains(self):
        (n1, s1, h1, g1), (n2, s2, h2, g2) = self.grids
        self.assertEqual((h1, s1), (F.HALF, E.NEAR_STEP))
        self.assertEqual(n1, int(2 * h1 / s1) + 1)
        self.assertEqual((h2, n2), (E.FAR_L / 2, int(E.FAR_L / E.FAR_STEP) + 1))
        self.assertGreater(g1.max(), 300)   # 둘레에 산(앞산 등)이 있다
        self.assertGreater(g2.max(), 1000)  # 바깥에 1,000m 넘는 산(팔공산·비슬산 쪽)이 있다

    @unittest.skipUnless(E.DEM_GRID.exists(), "dem_grid.npz 가 없어요")
    def test_near_ground_is_on_the_same_datum_as_the_inner_terrain(self):
        # 둘레 땅 높이는 안쪽 지형(odor_model_v1.terrain)과 같은 기준(가장 낮은 곳 0)·같은 돌기 깎기여야 한다.
        # 해발 높이를 그대로 쓰면 둘레 땅이 안쪽 지형보다 14m쯤 높아 낮은 건물·기차를 덮는다.
        g = np.load(E.DEM_GRID)
        z = E.debump(g["z"].astype(float)); z -= z.min()
        res, (X0, Y0, X1, Y1) = float(g["res"]), G.box()
        n, step, half, near = self.grids[0]
        near, d = near.reshape(n, n), []
        for r in range(0, n, 3):
            for c in range(0, n, 3):
                x, y = -half + c * step, half - r * step
                if X0 + 200 <= x <= X1 - 200 and Y0 + 200 <= y <= Y1 - 200:
                    d.append(near[r, c] - z[int(round((y - Y0) / res)), int(round((x - X0) / res))])  # z 는 남쪽 줄부터
        self.assertGreater(len(d), 1000)
        self.assertLess(np.median(np.abs(d)), 2)
        self.assertLess(abs(np.mean(d)), 1)


class Debump(unittest.TestCase):
    def test_narrow_bumps_go_and_wide_hills_stay(self):
        z = np.zeros((60, 60)); z[30, 30] = 40           # 건물 한 채 크기의 돌기
        self.assertLess(E.debump(z).max(), 1)
        yy, xx = np.mgrid[:60, :60]
        hill = 100 * np.exp(-((xx - 30) ** 2 + (yy - 30) ** 2) / (2 * 12 ** 2))  # 넓은 언덕
        self.assertGreater(E.debump(hill).max(), 90)


class MapUsesOuter(unittest.TestCase):
    def test_map_loads_outer_file_and_falls_back_without_it(self):
        self.assertIn('fetch("data/outer.bin"', HTML)
        self.assertIn("const terr = OUTER ? terr0.slice() :", HTML)  # 둘레가 없으면 전처럼 가장자리를 낮춘다
        self.assertIn("controls.maxPolarAngle = OUTER ? 1.45 : 1.32", HTML)

    def test_outer_is_not_used_for_odor(self):
        # 둘레 건물에는 냄새 단계 색을 칠하지 않는다(냄새 계산 밖)
        body = HTML[HTML.index("function loadOuterBuildings()"):HTML.index("function dimOuter(")]
        self.assertNotIn("lvColor", body)
        self.assertNotIn("paintBuilding", body)

    def test_outer_buildings_are_split_into_tiles(self):
        # 17만 동을 한 덩어리로 두면 늘 전부 그린다. 칸으로 나눠 화면 밖 칸은 그리지 않고, 끊어 만들어 화면이 멈추지 않게 한다
        body = HTML[HTML.index("function loadOuterBuildings()"):HTML.index("function dimOuter(")]
        self.assertIn("OUTER_TILE", body)
        self.assertIn("outerMesh = new THREE.Group()", body)
        self.assertIn("new THREE.Mesh(g, outerMat)", body)           # 칸마다 한 덩어리, 재질은 하나를 같이 쓴다
        self.assertIn("performance.now() - t0 < budget", body)
        self.assertIn("outerDim.value = on ? DIM : 0;", HTML)        # 동을 고르면 재질 하나에 막 색을 섞는다

    def test_sources_are_shown(self):
        self.assertIn("Copernicus DEM GLO-30", HTML)
        self.assertIn("국토교통부 GIS건물통합정보", HTML)



class IndustrialParks(unittest.TestCase):
    """산단: 모든 산단에 기호, 산단 안 건물은 한 색."""

    def test_park_names(self):
        self.assertEqual(E.park_name("서대구", "일반산업단지"), "서대구산단")
        self.assertEqual(E.park_name("성서4", "일반산업단지"), "성서4차산단")
        self.assertEqual(E.park_name("대구검단", "일반산업단지"), "검단산단")
        self.assertEqual(E.park_name("옥포", "농공단지"), "옥포농공단지")
        self.assertEqual(E.park_name("대구이시아폴리스", "일반산업단지"), "이시아폴리스")

    def test_outer_parks_are_outside_the_calculation_range(self):
        path = ROOT / "prototype" / "data" / "outer_parks.json"
        if not path.exists():
            self.skipTest("outer_parks.json 없음")
        import json
        X0, Y0, X1, Y1 = G.box()
        for name, x, y in json.loads(path.read_text(encoding="utf-8")):
            self.assertFalse(X0 <= x <= X1 and Y0 <= y <= Y1, name)
            self.assertTrue(abs(x) < E.HALF and abs(y) < E.HALF, name)

    def test_every_park_gets_a_pin(self):
        # 배출원이 아니거나 서비스 지역 밖인 산단도 기호를 놓는다(이름만 있는 글자 표시로 두지 않는다)
        self.assertNotIn("if (pk.dye || pk.src) addPin(", HTML)
        self.assertIn('fetch("data/outer_parks.json"', HTML)
        self.assertIn('dataset.g = "park"', HTML)

    def test_parks_that_are_not_sources_get_a_faint_pin(self):
        # 냄새 계산에 배출원으로 넣지 않은 산단만 옅게, 배출원 산단(dye·industry)과 처리 시설은 그대로
        self.assertIn('.pin[data-g="park"] { opacity: .45; }', HTML)
        self.assertIn('.pin[data-g="park"].open { opacity: 1; }', HTML)
        self.assertNotIn('.pin[data-g="industry"] { opacity', HTML)
        self.assertNotIn('.pin[data-g="dye"] { opacity', HTML)

    def test_buildings_inside_parks_share_one_color(self):
        self.assertIn("const IN_PARK =", HTML)
        self.assertIn("park ? BASE.factory :", HTML)
        self.assertIn("hot = !park &&", HTML)  # 산단 안 건물에는 냄새 단계 물을 들이지 않는다


class NoFlicker(unittest.TestCase):
    def test_hidden_particles_go_far_away(self):
        # 쓰지 않는 냄새 입자를 땅 밑 가까이 두면 둘레 바닥 너머로 비쳐 화면을 따라다니는 것처럼 보였다
        self.assertNotIn("= -9999", HTML)
        self.assertIn("const HIDE_Y = -1e7", HTML)

    def test_near_plane_follows_camera_distance(self):
        self.assertIn("function fitNear()", HTML)
        self.assertIn("controls.update(); fitNear();", HTML)
        # 둘레 지도를 앞으로 당기면(polygonOffset) 비스듬히 볼 때 건물 밑동을 덮는다. 바깥 산을 아래로 내려서 막는다
        self.assertNotIn("polygonOffset", HTML[HTML.index("const ctxMat"):HTML.index("const ctxPlane")])
        self.assertIn("const SINK = 60", HTML)



class OneGround(unittest.TestCase):
    """둘레 땅은 한 겹이다: 반투명 바닥을 범위 안에 깔거나(건물을 덮는다) 아래로 내리면(가장자리에서 두 겹으로 비친다) 안 된다."""

    def test_page_reads_relative_heights_in_metres(self):
        self.assertIn("dv.getUint32(4, true) !== 3", HTML)                 # 옛 판(해발 높이)은 쓰지 않는다
        self.assertIn("Float32Array.from(new Int16Array(", HTML)
        self.assertIn("v => v / 10", HTML)
        self.assertEqual((E.VERSION, E.H_UNIT), (3, 10))

    def test_outer_ground_stays_under_the_inner_terrain_inside_the_range(self):
        self.assertIn("const CTX_UNDER = 1", HTML)
        self.assertIn("N.h[r * N.n + c] = lo - CTX_UNDER", HTML)
        self.assertNotIn("CTX_SINK", HTML)

    def test_outer_ground_is_opaque_and_cut_out_of_the_range(self):
        self.assertIn("transparent: !OUTER, depthWrite: !!OUTER", HTML)      # 둘레 지형은 불투명한 땅 한 겹
        body = HTML[HTML.index("const ctxPlane ="):HTML.index("scene.add(ctxPlane)")]
        self.assertIn("geo.setIndex(keep)", body)                            # 범위 안쪽 세모는 뺀다
        self.assertIn("mix( uFar, sampledDiffuseColor.rgb, sampledDiffuseColor.a )", body)  # 그림의 투명한 가장자리는 바깥 땅 색으로

    def test_fade_band_is_backed_by_the_same_terrain_shape(self):
        body = HTML[HTML.index("const ctxPlane ="):HTML.index("scene.add(ctxPlane)")]
        self.assertIn('bg.setAttribute("position", tp)', body)              # 안쪽 지형 그물의 꼭짓점을 그대로 쓴다
        self.assertIn("polygonOffsetFactor: 1", body)                        # 뒤로만 민다(앞으로 당기면 건물 밑동을 덮는다)

    def test_dim_film_follows_the_outer_ground(self):
        body = HTML[HTML.index("const ctxDim = (() => {"):HTML.index("const inZoneCache")]
        self.assertIn("sq(CONTEXT_L / 2, hole)", body)                       # 평평한 막은 둘레 지형 밖만
        self.assertIn("terrAt(x, y) * EXAG + DIM_IN - y0", body)             # 경계에서 안쪽 막과 높이를 맞춘다

class OdorFadesAtRangeEdge(unittest.TestCase):
    """냄새 색은 계산 범위 끝에서 뚝 잘리지 않게 옅어진다. 그림만 바꾸고 단계·계산은 그대로다."""

    def test_fade_is_applied_only_to_the_painted_alpha(self):
        body = HTML[HTML.index("function paintOdor("):HTML.index("function zoneOf(")]
        self.assertIn("const E = odorEdgeFade();", body)
        self.assertIn("texData[j + 3] = A * E[i];", body)             # 투명도에만 곱한다
        self.assertNotIn("E[i]", HTML[HTML.index("function fitModel("):HTML.index("function mapFrame(")])  # 단계 숫자는 건드리지 않는다

    def test_service_dongs_keep_their_color(self):
        # 범위 동쪽 끝에 걸친 서비스 동(고성동·침산1·3동)의 색이 지워지면 안 된다
        body = HTML[HTML.index("function odorEdgeFade()"):HTML.index("function paintOdor(")]
        self.assertIn("D.zones.forEach(z => zoneCells(z).forEach(c => { keep[c] = 1; }));", body)
        self.assertIn("(1 - (1 - sm(Math.min(1, d / ODOR_FADE))) * (1 - k)) * sm(Math.min(1, d / ODOR_RIM))", body)
        self.assertIn("const ODOR_FADE = 800, ODOR_RIM = 120;", HTML)

    def test_fade_formula(self):
        # 화면 식을 그대로 옮긴 것: 서비스 동 안(k=1)은 맨 끝 120m 만, 그 밖(k=0)은 800m 에 걸쳐 옅어진다
        sm = lambda v: v * v * (3 - 2 * v)
        f = lambda d, k: (1 - (1 - sm(min(1, d / 800))) * (1 - k)) * sm(min(1, d / 120))
        self.assertEqual(f(200, 1), 1)
        self.assertLess(f(20, 1), 0.1)
        self.assertEqual(f(800, 0), 1)
        self.assertAlmostEqual(f(400, 0), 0.5)
        self.assertLess(f(100, 0), 0.05)

    def test_particles_and_buildings_follow_the_fade(self):
        self.assertIn("s += W8[f[i]] * E[i]", HTML)
        self.assertIn("* odorEdge[cellOf(x, y)]", HTML)

    def test_the_fade_is_explained_to_residents(self):
        self.assertEqual(HTML.count("그 끝으로 갈수록 색을 옅게 칠해요(단계는 그대로예요)"), 2)


if __name__ == "__main__":
    unittest.main()


class Shadows(unittest.TestCase):
    """그림자 범위(해 방향으로 돌아간 네모)가 지도 위에 보이지 않고, 둘레 건물도 안쪽 건물처럼 그림자가 있다."""

    def test_low_sun_does_not_cast_hill_shadows(self):
        # 해가 낮을 때 산 그림자를 그리면 그림자 범위 안만 산 그늘에 들어, 어두운 마름모가 지도를 따라다닌다
        self.assertIn("HILL_SHADOW_EL = 20 * Math.PI / 180", HTML)
        self.assertIn("terrainMesh.castShadow = sunEl >= HILL_SHADOW_EL;", HTML)

    def test_shadow_direction_keeps_a_minimum_sun_height(self):
        self.assertIn("SHADOW_MIN_EL = 12 * Math.PI / 180", HTML)
        self.assertIn("const e = Math.max(el, SHADOW_MIN_EL); sunEl = el;", HTML)
        self.assertNotIn("Math.max(el, 4 * Math.PI / 180)", HTML)

    def test_outer_buildings_cast_and_receive_shadows(self):
        self.assertIn("m.castShadow = m.receiveShadow = true; outerMesh.add(m);", HTML)

    def test_shadow_layer_only_where_odor_colour_is_painted(self):
        # 냄새 색 위 그림자 층을 냄새 색이 없는 칸에도 얹으면, 계산 범위 안의 그림자만 두 번 그려져 범위 안이 밖보다 어둡다
        self.assertIn('sh.uniforms.uOdor = { value: tex };', HTML)
        self.assertIn('gl_FragColor.a *= texture2D( uOdor, vOdorUv ).a;', HTML)
        self.assertIn("new THREE.ShadowMaterial({ color: 0x1d2533, opacity: SHADE_OP,", HTML)
        self.assertIn("shade.material.opacity = SHADE_OP * (1 - 0.7 * cloud);", HTML)
        self.assertNotIn("shade.material.opacity = 0.28", HTML)

    def test_no_debug_hook_left(self):
        self.assertNotIn("__TMP", HTML)


class NoBuildingsInMidRiver(unittest.TestCase):
    """강 한가운데(물가에서 WATER_IN_M 넘게 안쪽)에 놓인 둘레 건물은 뺀다. 물가 건물은 남긴다."""

    def test_rule(self):
        self.assertEqual(E.WATER_IN_M, 20.0)
        self.assertTrue(E.RIVERS.exists())

    def test_missing_river_file_removes_nothing(self):
        self.assertIsNone(E.deep_water(ROOT / "data" / "raw" / "boundary" / "no_such_file.json"))

    def test_deep_water_keeps_the_bank(self):
        import json
        import shapely.geometry as sg
        from shapely.ops import unary_union
        fs = json.loads(E.RIVERS.read_text(encoding="utf-8"))["features"]
        water = unary_union([G.geom_to_local(sg.shape(f["geometry"])).buffer(0) for f in fs])
        wet = E.deep_water()
        edge = water.exterior if water.geom_type == "Polygon" else max(water.geoms, key=lambda g: g.area).exterior
        on_bank = edge.interpolate(0.5, normalized=True)
        self.assertFalse(wet.contains(on_bank))
        self.assertTrue(wet.contains(sg.Point(-6120, -5603)))  # 낙동강 한가운데에 놓여 있던 건물 자리

    def test_outer_file_has_no_building_in_mid_river(self):
        import shapely.geometry as sg
        wet = E.deep_water(inset=E.WATER_IN_M + 5)  # 파일은 0.5m 칸으로 반올림해 대표 점이 조금 달라, 5m 여유를 둔다
        _, blds, _ = read_bin()
        deep = [r for _, r in blds if wet.contains(sg.Polygon(r).representative_point())]
        self.assertEqual(len(deep), 0)


class OuterParksAndDim(unittest.TestCase):
    """둘레 산단 건물은 안쪽 산단 건물과 같은 진한 회색이고, 동을 고르면 둘레 건물도 땅과 같은 막 색으로 어두워진다."""

    def test_park_buildings_are_flagged_in_the_file(self):
        read_bin()
        self.assertEqual(E.PARK_BIT, 0x8000)
        self.assertGreater(sum(PARK_FLAGS), 3000)           # 성서2·4차, 검단, 왜관 등
        self.assertLess(sum(PARK_FLAGS), len(PARK_FLAGS) * 0.05)

    def test_flag_matches_the_official_park_boundary(self):
        import shapely.geometry as sg
        _, blds, _ = read_bin()
        parks = E.park_areas()
        hit = lambda r: (lambda c: any(p.contains(c) for _, p in parks))(sg.Polygon(r).representative_point())
        idx = list(range(0, len(blds), 97))                 # 고르게 뽑아 본다
        wrong = sum(hit(blds[i][1]) != PARK_FLAGS[i] for i in idx)
        self.assertLessEqual(wrong, len(idx) * 0.002)       # 파일은 0.5m 칸으로 반올림해 경계 위 건물이 드물게 엇갈린다

    def test_map_paints_park_buildings_like_inner_ones(self):
        self.assertIn("const OUTER_BIT = 0x8000, OUTER_PARK = new THREE.Color(0x6c7480)", HTML)
        self.assertIn("factory: new THREE.Color(0x6c7480)", HTML)   # 안쪽 산단 건물 색과 같은 값
        self.assertIn("vertexColors: true", HTML)
        self.assertIn("dv.getUint16(o + 2, true) & (OUTER_BIT - 1)", HTML)

    def test_selected_dong_dims_outer_buildings_with_the_ground_film_colour(self):
        self.assertIn("setRGB(18 / 255, 22 / 255, 30 / 255).convertLinearToSRGB()", HTML)  # ctxDim 막과 같은 값
        self.assertIn("gl_FragColor.rgb = mix(gl_FragColor.rgb, uDimCol, uDim);", HTML)
        self.assertIn("dimMix(outerMat, outerDim);", HTML)
        self.assertNotIn("outerMat.color.copy(OUTER_COL).multiplyScalar", HTML)


class NoGapAtRangeEdge(unittest.TestCase):
    """계산 범위 끝을 따라 건물 없는 띠가 생기지 않는다: 네모에 걸친 건물은 네모 밖 부분을 둘레 건물로 넣는다."""

    def test_outside_part(self):
        import shapely.geometry as sg
        dom = sg.box(0, 0, 100, 100)
        self.assertIsNone(E.outside_part(sg.box(10, 10, 20, 20), dom))                      # 네모 안: 안쪽 자료가 맡는다
        far = sg.box(200, 0, 210, 10)
        self.assertIs(E.outside_part(far, dom), far)                                        # 네모 밖: 그대로
        self.assertAlmostEqual(E.outside_part(sg.box(90, 0, 120, 10), dom).area, 200.0)     # 걸침: 밖 부분만

    def test_buildings_reach_the_range_edge(self):
        # 동쪽 끝(x = X1) 바로 밖 40m 띠에도 둘레 건물이 있다(전에는 무게중심 100m 안을 통째로 빼서 비어 있었다)
        _, blds, _ = read_bin()
        X0, Y0, X1, Y1 = G.box()
        near = [r for _, r in blds if X1 <= r[:, 0].min() < X1 + 40 and Y0 < r[:, 1].mean() < Y1]
        self.assertGreater(len(near), 50)


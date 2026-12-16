"""3D 지형 그물의 꼭짓점 높이가 꼭짓점이 선 자리의 땅 높이인지 본다(주민 지도 index.html, 구청 시뮬레이션 sim3d.js).

지형 그물은 꼭짓점 NX 개로 계산 범위 W 를 덮어, 꼭짓점 c 는 X0 + c·W/(NX-1) 에 선다.
칸 c 의 가운데는 X0 + (c+0.5)·RES 라 가장자리로 갈수록 반 칸(20m)까지 어긋난다.
전에는 꼭짓점 c 에 칸 c 높이를 그대로 세워 높이가 반 칸 옆에 섰다(평균 1.2m·최대 15m 어긋남, 2026-12-16 고침).
이제는 꼭짓점 자리의 높이를 칸 가운데 값들에서 이어(양선형) 구한다(vertexHeights).
"""
import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")
JS3D = (ROOT / "prototype" / "sim3d.js").read_text(encoding="utf-8")
DATA = ROOT / "prototype" / "data" / "data.js"
NODE = shutil.which("node") or next((p for p in [os.path.expanduser("~/.local/node/bin/node")] if os.path.exists(p)), None)
FN = re.compile(r"^function vertexHeights\(h, nx, ny\) \{\n.*?^\}\n", re.S | re.M)


def run(fn: str, body: str):
    r = subprocess.run([NODE, "-e", fn + body], capture_output=True, text=True)
    if r.returncode:
        raise AssertionError(r.stderr[-2000:])
    return json.loads(r.stdout)


def expected(h: np.ndarray, nx: int, ny: int) -> np.ndarray:
    """꼭짓점 (c, r) 자리(칸 번호로 c·nx/(nx-1) − 0.5)의 높이를 칸 가운데 값들에서 양선형으로 이은 값. 범위 밖은 가장자리 칸 값."""
    from scipy.interpolate import RegularGridInterpolator
    it = RegularGridInterpolator((np.arange(ny), np.arange(nx)), h.reshape(ny, nx))
    fc = np.clip(np.arange(nx) * nx / (nx - 1) - 0.5, 0, nx - 1)
    fr = np.clip(np.arange(ny) * ny / (ny - 1) - 0.5, 0, ny - 1)
    R, C = np.meshgrid(fr, fc, indexing="ij")
    return it(np.c_[R.ravel(), C.ravel()])


class SourceTest(unittest.TestCase):
    def test_same_helper_in_both_maps(self):
        """주민 지도와 구청 시뮬레이션이 같은 꼭짓점 높이 계산을 쓴다."""
        a, b = FN.search(INDEX), FN.search(JS3D)
        self.assertIsNotNone(a)
        self.assertIsNotNone(b)
        self.assertEqual(a.group(0), b.group(0))

    def test_mesh_and_surface_reads_use_vertex_heights(self):
        """그물 높이와 그물 겉면을 읽는 곳(다리 끝 zSurf, 막 경계 terrAt, 둘레 땅 낮추기, 시뮬레이션 zAt)이 모두 꼭짓점 높이를 쓴다."""
        self.assertIn("vterr = vertexHeights(terr, NX, NY)", INDEX)
        self.assertIn("const g = terrainGeo(vterr);", INDEX)
        self.assertIn("h = (rr, cc) => vterr[rr * NX + cc];", INDEX)                     # zSurf
        self.assertIn("return (vterr[r * NX + c] * (1 - u)", INDEX)                       # terrAt
        self.assertIn("lo = Math.min(lo, vterr[gr * NX + gc])", INDEX)                    # 둘레 땅은 그물 밑으로
        self.assertNotIn("terrainGeo(terr)", INDEX)
        self.assertIn("vterr = vertexHeights(terr, NX, NY)", JS3D)
        self.assertIn("p.setY(i, vterr[(NY - 1 - Math.floor(i / NX)) * NX + i % NX] * EXAG)", JS3D)
        self.assertIn("h = (rr, cc) => vterr[rr * NX + cc];", JS3D)                       # zAt


@unittest.skipUnless(NODE, "node 가 없어 꼭짓점 높이 확인을 건너뛴다")
class VertexHeightTest(unittest.TestCase):
    FN = FN.search(INDEX).group(0)

    def test_plane_is_reproduced_exactly(self):
        """칸 높이가 평면(동쪽으로 0.3m/칸, 북쪽으로 0.7m/칸 오름)이면 꼭짓점 높이는 꼭짓점 자리의 평면 높이다(가장자리 반 칸은 가장자리 칸 값)."""
        nx, ny = 9, 7
        out = run(self.FN, f"""
const nx = {nx}, ny = {ny}, h = [];
for (let r = 0; r < ny; r++) for (let c = 0; c < nx; c++) h.push(10 + 0.3 * c + 0.7 * r);
console.log(JSON.stringify(Array.from(vertexHeights(h, nx, ny))));""")
        fc = np.clip(np.arange(nx) * nx / (nx - 1) - 0.5, 0, nx - 1)
        fr = np.clip(np.arange(ny) * ny / (ny - 1) - 0.5, 0, ny - 1)
        want = (10 + 0.3 * fc[None, :] + 0.7 * fr[:, None]).ravel()
        self.assertLess(np.abs(np.array(out) - want).max(), 1e-4)
        # 가운데 꼭짓점(c = (nx-1)/2)은 칸 가운데와 같은 자리라 그 칸 값 그대로다
        self.assertAlmostEqual(out[(ny // 2) * nx + nx // 2], 10 + 0.3 * (nx // 2) + 0.7 * (ny // 2), places=4)

    def test_real_terrain_heights_sit_where_the_vertices_are(self):
        """실제 지형(data.js)에서 꼭짓점 높이가 꼭짓점 자리의 땅 높이와 같고, 칸 값을 그대로 세웠을 때는 가장자리에서 크게 어긋난다."""
        t = DATA.read_text(encoding="utf-8")
        d = json.loads(t[t.index("{"):t.rindex("}") + 1])
        nx, ny = d["meta"]["nx"], d["meta"]["ny"]
        h = np.array(d["terrain"], float)
        out = run(self.FN, f"""
const fs = require("fs"), t = fs.readFileSync({json.dumps(str(DATA))}, "utf8"), d = JSON.parse(t.slice(t.indexOf("{{"), t.lastIndexOf("}}") + 1));
const v = vertexHeights(d.terrain, d.meta.nx, d.meta.ny);
console.log(JSON.stringify(Array.from(v, x => Math.round(x * 1000) / 1000)));""")
        want = expected(h, nx, ny)
        self.assertEqual(len(out), nx * ny)
        self.assertLess(np.abs(np.array(out) - want).max(), 0.01)
        self.assertGreater(np.abs(h - want).max(), 5)  # 칸 값을 그대로 세우면 가장자리 비탈에서 5m 넘게 어긋난다


if __name__ == "__main__":
    unittest.main()

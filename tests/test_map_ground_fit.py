"""3D 지도에서 땅 위에 놓는 것이 땅 겉면에 붙는지 본다(주민 지도 index.html, 구청 시뮬레이션 sim3d.js).

전에는 건물 밑동을 가운데 칸 땅 높이에만 맞춰, 비탈의 큰 건물은 내리막 쪽 밑동이 떠 보였다(바닥 모양 건물 1%, 상자 건물 16%).
산단 경계선은 꼭짓점만 땅 높이에 놓고 곧게 이어, 긴 변이 언덕 밑으로 들어갔다(9.4%, 2026-12-16 점검).
이제 건물 밑동은 바닥 밑 땅 중 가장 낮은 곳보다 2m 아래(zLowUnder)에 두고,
산단 경계선은 20m마다 나눠 그물 겉면 위에 긋고 계산 범위에서 잘린 변은 긋지 않는다(drapeSegs).
"""
import json
import math
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")
JS3D = (ROOT / "prototype" / "sim3d.js").read_text(encoding="utf-8")
NODE = shutil.which("node") or next((p for p in [os.path.expanduser("~/.local/node/bin/node")] if os.path.exists(p)), None)


def fn(name: str) -> str:
    m = re.search(rf"^function {name}\(.*?^\}}\n", INDEX, re.S | re.M)
    assert m, name
    return m.group(0)


# 지형 대신 쓰는 땅: 가운데(0, 0)에 높이 50 언덕, x = 300 에 깊이 30 골짜기(남북으로 길다)
STUB = """
const X0 = -1000, X1 = 1000, Y0 = -1000, Y1 = 1000;
function zSurf(x, y) { return 50 * Math.exp(-(x * x + y * y) / (200 * 200)) - 30 * Math.exp(-((x - 300) ** 2) / (15 * 15)); }
const THREE = { Vector3: class { constructor(x, y, z) { Object.assign(this, { x, y, z }); } },
  BufferGeometry: class { setFromPoints(p) { this.pts = p; return this; } } };
"""


def run(body: str):
    r = subprocess.run([NODE, "-e", STUB + fn("zLowUnder") + fn("drapeSegs") + body], capture_output=True, text=True)
    if r.returncode:
        raise AssertionError(r.stderr[-2000:])
    return json.loads(r.stdout)


class SourceTest(unittest.TestCase):
    def test_buildings_sit_on_lowest_ground(self):
        """바닥 모양 건물과 상자 건물(주민 지도), 상자 건물(구청 시뮬레이션) 모두 바닥 밑 가장 낮은 땅보다 2m 아래에서 세운다."""
        self.assertIn("const y0 = n ? Math.min(z - 4, zLowUnder(fx, fy) - 2) : z - 4;", INDEX)
        self.assertIn("const top = zAt(x, y) + h * 1.4, y0 = Math.min(zAt(x, y) - 1, zLowUnder(xs, ys) - 2);", INDEX)
        self.assertNotIn("y0 = z - 4, y1 = z + h * 1.4", INDEX)
        self.assertIn("const y0 = lo - 2, top = zAt(x, y) - 1 + h * BLD_K;", JS3D)
        self.assertNotIn("at3.set(x, zAt(x, y) - 2, -y)", JS3D)

    def test_park_lines_follow_the_ground(self):
        """산단 경계선은 꼭짓점만 잇지 않고 땅 겉면을 따라 긋는다."""
        self.assertIn("new THREE.LineSegments(drapeSegs(pk.poly, 3)", INDEX)
        self.assertIn("new THREE.LineSegments(drapeSegs(D.park, 3)", INDEX)
        self.assertNotIn("pk.poly.map(([x, y]) => new THREE.Vector3(x, zAt(x, y) + 3, -y))", INDEX)


@unittest.skipUnless(NODE, "node 가 없어 땅 겉면 계산 확인을 건너뛴다")
class GroundFitTest(unittest.TestCase):
    def test_drape_follows_surface_in_short_pieces(self):
        """언덕을 넘는 변도 20m 넘지 않는 토막으로 나눠, 토막 끝이 모두 땅 겉면 + 띄운 높이에 선다."""
        out = run("""
const g = drapeSegs([[-500, 0], [500, 0], [500, 50], [-500, 50], [-500, 0]], 3);
console.log(JSON.stringify(g.pts.map(p => [p.x, -p.z, p.y])));""")
        self.assertEqual(len(out) % 2, 0)
        for x, y, z in out:
            want = 50 * math.exp(-(x * x + y * y) / 200 ** 2) - 30 * math.exp(-((x - 300) ** 2) / 15 ** 2) + 3
            self.assertAlmostEqual(z, want, places=6)
        for (ax, ay, _), (bx, by, _) in zip(out[0::2], out[1::2]):
            self.assertLessEqual(math.hypot(bx - ax, by - ay), 20 + 1e-9)
        # 언덕 꼭대기(0, 0) 근처를 지난다: 꼭짓점만 이었으면 높이 3 이었을 자리가 땅 위 53 에 선다
        self.assertGreater(max(z for x, y, z in out if abs(y) < 1e-9), 50)

    def test_edges_cut_by_the_domain_are_not_drawn(self):
        """계산 범위 가장자리(X0·X1·Y0·Y1)를 따라가는 변은 긋지 않고, 안쪽 변만 긋는다."""
        out = run("""
const g = drapeSegs([[-1000, 0], [-500, 0], [-500, 1000], [-1000, 1000], [-1000, 0]], 0);
console.log(JSON.stringify(g.pts.map(p => [p.x, -p.z])));""")
        xs, ys = [p[0] for p in out], [p[1] for p in out]
        drawn = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(out[0::2], out[1::2]))
        self.assertAlmostEqual(drawn, 500 + 1000, places=6)   # 아래 변(500)과 오른쪽 변(1000)만
        self.assertTrue(all(not (x == -1000 and abs(y - 500) < 400) for x, y in zip(xs, ys)))  # 왼쪽 변(x = X0) 가운데는 없다
        self.assertFalse(any(y == 1000 and -900 < x < -600 for x, y in zip(xs, ys)))           # 위쪽 변(y = Y1) 가운데도 없다

    def test_lowest_ground_reads_between_corners(self):
        """바닥 네 모서리가 모두 골짜기 밖이어도, 변이 골짜기를 지나면 그 깊이까지 읽는다."""
        out = run("""
const xs = [260, 340, 340, 260], ys = [-20, -20, 20, 20];
console.log(JSON.stringify([zLowUnder(xs, ys), Math.min(...xs.map((x, i) => zSurf(x, ys[i])))]));""")
        low, corners = out
        self.assertLess(low, corners - 20)
        self.assertLess(low, -20)


if __name__ == "__main__":
    unittest.main()

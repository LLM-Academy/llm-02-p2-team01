"""강·하천 물결 방향(prototype/waterflow.js) 테스트.

실행: .venv/bin/python -m unittest discover -s tests
node 로 waterflow.js 를 직접 불러 확인한다. node 가 없는 컴퓨터에서는 건너뛴다.
"""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MOD = ROOT / "prototype" / "waterflow.js"


def find_node():
    for c in (shutil.which("node"), str(Path.home() / ".local" / "node" / "bin" / "node")):
        if c and Path(c).exists():
            return c
    return None


NODE = find_node()


def run_js(expr):
    """waterflow.js 를 m, 지도 자료(data.js)를 D 로 두고 expr 의 값을 JSON 으로 돌려받는다."""
    code = (
        'import fs from "fs";'
        f"const m = await import({json.dumps(MOD.as_uri())});"
        f'const w = {{}}; new Function("window", fs.readFileSync({json.dumps(str(ROOT / "prototype" / "data" / "data.js"))}, "utf8"))(w);'
        "const D = w.SUMGIL_DATA; const big = [...D.water].sort((a, b) => b.area - a.area)[0];"
        "const byName = n => D.water.find(x => x.name === n);"
        f"console.log(JSON.stringify({expr}));"
    )
    out = subprocess.run([NODE, "--input-type=module", "-e", code], capture_output=True, text=True, timeout=60)
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, "node 가 없어 waterflow.js 테스트를 건너뛴다")
class FlowDirections(unittest.TestCase):
    def test_main_river_flows_to_its_west_end(self):
        segs = run_js("m.riverDirs(D.river)")
        self.assertEqual(len(segs), run_js("D.river.length"))
        for s in segs:
            self.assertAlmostEqual(s["dir"][0] ** 2 + s["dir"][1] ** 2, 1, places=6)
        # 줄기의 서쪽 끝이 하류: 토막마다 줄기를 따라 서쪽 끝으로 가는 쪽(굽은 곳에서는 잠깐 다른 쪽을 볼 수 있다)
        self.assertLess(segs[0]["a"][0], segs[-1]["b"][0])  # 자료는 서쪽 끝에서 시작한다
        for s in segs:
            self.assertGreater((s["a"][0] - s["b"][0]) * s["dir"][0] + (s["a"][1] - s["b"][1]) * s["dir"][1], 0)
        self.assertLess(sum(s["dir"][0] for s in segs), 0)  # 전체로는 서쪽

    def test_flow_picture_follows_the_range_shape(self):
        # 방향 그림은 계산 범위 비율대로(가로 16km × 세로 9.6km → 2048 × 1229점)
        self.assertEqual(run_js("m.texDims([-12000, -4000, 4000, 5600], 2048)"), [2048, 1229])
        self.assertEqual(run_js("m.texDims([-4000, -4000, 4000, 4000], 1024)"), [1024, 1024])

    def test_order_of_points_does_not_change_the_direction(self):
        a = run_js("m.riverDirs(D.river).map(s => s.dir)")
        b = run_js("m.riverDirs([...D.river].reverse().map(l => [...l].reverse())).map(s => s.dir).reverse()")
        for p, q in zip(a, b):
            self.assertAlmostEqual(p[0], q[0], places=6)
            self.assertAlmostEqual(p[1], q[1], places=6)

    def test_streams_flow_toward_the_main_river(self):
        # 팔거천은 금호강 북쪽에서 내려오고, 달서천은 금호강 쪽(서북쪽)으로 간다
        pal = run_js('m.streamDirs(byName("팔거천").poly, m.ringSegs(big.poly))')
        dal = run_js('m.streamDirs(byName("달서천").poly, m.ringSegs(big.poly))')
        self.assertLess(pal["axis"][1], -0.8)
        self.assertLess(dal["axis"][0], -0.8)
        for s in (pal, dal):
            self.assertTrue(s["edges"])
            for e in s["edges"]:  # 물가 변의 방향은 모두 하천 전체 방향과 같은 쪽
                self.assertGreater(e["dir"][0] * s["axis"][0] + e["dir"][1] * s["axis"][1], 0)

    def test_stream_far_from_the_main_river_stays_still(self):
        # 금호강과 만나지 않는 하천은 방향을 정할 근거가 없어 흐르게 하지 않는다
        far = run_js('m.streamDirs(byName("대명천").poly, m.ringSegs(big.poly))')
        self.assertEqual(far, {"axis": [0, 0], "edges": []})

    def test_flat_point_list_is_accepted(self):
        self.assertEqual(run_js('m.streamDirs(byName("팔거천").poly.flat(), m.ringSegs(big.poly)).axis'),
                         run_js('m.streamDirs(byName("팔거천").poly, m.ringSegs(big.poly)).axis'))


class Files(unittest.TestCase):
    def test_flow_is_marked_as_assumption(self):
        # 방향·빠르기는 가정이라고 화면 출처 문구에 적는다
        html = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")
        line = next(l for l in html.splitlines() if "강물이 흐르는 방향" in l)
        self.assertIn("가정", line)
        self.assertIn("실제 유속이 아니에요", line)

    def test_module_only_draws(self):
        src = MOD.read_text(encoding="utf-8")
        for word in ("fetch(", "XMLHttpRequest", "localStorage", "sessionStorage", "console.log"):
            self.assertNotIn(word, src)


if __name__ == "__main__":
    unittest.main()

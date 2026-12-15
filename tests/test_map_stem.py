"""첫 화면 지도의 냄새 줄기가 예측 모델 몫 1순위 배출원에서 시작하는지 본다(prototype/index.html stemFrom, prototype/data/stems.js).

실행: .venv/bin/python -m unittest discover -s tests
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "prototype" / "data"
HTML = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")
NODE = shutil.which("node")


def load(name):
    t = (DATA / name).read_text(encoding="utf-8")
    return json.loads(t[t.index("{"):t.rindex("}") + 1])


def func(name):
    i = HTML.index(f"function {name}(")
    return HTML[i:HTML.index("\n}\n", i) + 3]


class StemDataTest(unittest.TestCase):
    def setUp(self):
        self.T, self.S, self.D = load("stems.js"), json.loads((ROOT / "backend" / "suspects.json").read_text(encoding="utf-8")), load("data.js")

    def test_same_order_as_officer_candidates(self):
        """구청 화면 의심 후보와 같은 몫 순서다. 64개 바람 조건 × 센서 동."""
        S, pts = self.S, self.T["points"]
        cands = [i for i, c in enumerate(S["cands"]) if c not in S["areaParks"]]
        self.assertEqual(len(pts), len(cands))
        self.assertEqual(len(self.T["rank"]), 64)
        for k, zones in self.T["rank"].items():
            for zid, got in zones.items():
                share = dict(S["share"][k][zid])
                want = [share[cands[n]] for n in got]
                self.assertEqual(want, sorted(want, reverse=True))
                self.assertEqual(len(got), sum(1 for i in cands if share.get(i, 0) >= 1))

    def test_points_are_real_sources_without_shares(self):
        """시작점은 실제 배출원 자리다. 주민 화면이 받는 파일이라 몫·종류·이름은 담지 않는다."""
        real = {tuple(p) for p in self.D["sources"]} | {(f["x"], f["y"]) for f in self.D["facilities"]} | \
            {(q["x"], q["y"]) for q in load("emitters.js")["industry"]}
        self.assertTrue(all(tuple(p) in real for p in self.T["points"]))
        self.assertEqual(set(self.T), {"points", "rank"})


@unittest.skipUnless(NODE, "node 가 없어 계산 확인을 건너뛴다")
class StemFromTest(unittest.TestCase):
    def run_js(self, expr):
        consts = re.search(r"const CARRY_CALM = .*", HTML).group(0) + "\n" + HTML[HTML.index("const MEANDER = "):HTML.index("// a 에서 b 까지")]
        js = (consts + "\nconst window = { SUMGIL_STEMS: { points: [[0, 3000], [0, -500], [0, 800]], rank: { k: { A: [0, 2], B: [1, 2], C: [1] } } } }, VENTS = [[0, 400]];\n" +
              func("hillOpen") + func("carryDecay") + re.search(r"const carryVal = .*", HTML).group(0) + "\n" + func("upwindVent") + func("stemFrom") + f"console.log(JSON.stringify({expr}))")
        return json.loads(subprocess.run([NODE, "-e", js], capture_output=True, text=True, check=True).stdout)

    def test_starts_at_top_share(self):
        """북풍(센서는 원점): 더 가까운 배출원이 있어도 몫 1순위에서 시작한다. 밤 배출 배율이 붙은 조건 이름도 읽는다."""
        self.assertEqual(self.run_js("[stemFrom('k', 'A', [0, 0], 0, 1, false).v, stemFrom('k_e0.5', 'A', [0, 0], 0, 1, true).v]"), [[0, 3000], [0, 3000]])

    def test_skips_sources_downwind(self):
        """1순위가 센서보다 바람 아래쪽이면 다음 순위, 알맞은 곳이 없으면 바람 위쪽에서 가장 덜 묽어지는 배출원."""
        self.assertEqual(self.run_js("['B', 'C', 'Z'].map(z => stemFrom('k', z, [0, 0], 0, 1, false).v)"), [[0, 800], [0, 400], [0, 400]])

    def test_same_spread_as_server(self):
        """줄기가 옅어지는 정도가 서버(carry_ou)와 같고, 흔들림 값은 실측 자료(wind_meander.json) 그대로다."""
        from backend import forecast as F
        real = json.loads((ROOT / "data" / "processed" / "wind_meander.json").read_text(encoding="utf-8"))
        for p, rows in F.MEANDER.items():
            self.assertEqual({f"{p}_{s}": [v, t] for s, v, t in rows}, {k: [real["sigma_v"][k], real["tl"][k]] for k in real["tl"] if k.startswith(p)})
        for ws, night in ((0.4, True), (1.2, True), (3.0, False), (6.0, False)):
            x, y = 400, -1500
            want = F.carry_ou(4, [0, 0], [x, y], 0, ws, night)
            got = self.run_js(f"carryVal({F.OU_EDGES[2]}, [0, 0], {x}, {y}, 0, {ws}, {str(night).lower()})")
            self.assertAlmostEqual(got, want, places=6)

    def test_hill_blocks_at_night_only(self):
        """밤 약한 바람은 사이에 높은 산이 있으면 잇지 않는다. 낮이나 센 바람은 넘는다."""
        setup = "(() => { globalThis.D = { meta: { res: 40, climb: { '1.0': 60 } }, terrain: [30, 90, 30] }; globalThis.cellOf = x => Math.floor(x / 40); return "
        self.assertEqual(self.run_js(setup + "[hillOpen([0, 0], [110, 0], 1, true), hillOpen([0, 0], [110, 0], 1, false), hillOpen([0, 0], [110, 0], 5, true), hillOpen([0, 0], [30, 0], 1, true)]; })()"),
                         [False, True, True, True])


if __name__ == "__main__":
    unittest.main()

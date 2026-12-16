"""구청 "배출 변경 시뮬레이션" 화면의 잔잔한 바람 그림(prototype/screens/public-sim.html "잔잔할 때 그림", prototype/sim3d.js 연기)을 본다.

- AGENTS.md: 고요하면(0.3m/s 미만, 보퍼트 풍력 0) 흐름 모양을 그리지 않고, 단계 2 이상인 실제 배출원 자리에서 피어오르고 둘레에 고인 색으로 보인다.
  첫 화면 3D 지도(index.html calmVents·ventPaint·risePts)와 같은 값을 쓴다.
- 그림만 바꾸고 동 단계 숫자는 그대로다(예보와 같은 계산). 기상청 예보 바람에서만 잔잔할 수 있다(직접 고른 바람은 0.5m/s 이상).
- 시뮬레이션에서 끈 배출원은 피어오르지 않고, 옮기거나 새로 놓은 배출원은 그 자리에서 피어오른다.
실행: .venv/bin/python -m unittest discover -s tests
"""
import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIM = (ROOT / "prototype" / "screens" / "public-sim.html").read_text(encoding="utf-8")
JS3D = (ROOT / "prototype" / "sim3d.js").read_text(encoding="utf-8")
INDEX = "\n".join((ROOT / "prototype" / f).read_text(encoding="utf-8") for f in ("index.html", "stem.js"))
FORECAST = (ROOT / "backend" / "forecast.py").read_text(encoding="utf-8")
DATA = ROOT / "prototype" / "data" / "data.js"
SIMJS = ROOT / "prototype" / "data" / "sim.js"
NODE = shutil.which("node") or next((p for p in [os.path.expanduser("~/.local/node/bin/node")] if os.path.exists(p)), None)


def const(src: str, name: str) -> str:
    """const A = 1, B = [..] 처럼 적은 값 하나를 글자 그대로 꺼낸다."""
    m = re.search(rf"\b{name} = (\[[^\]]*\]|[\d.]+)", src)
    assert m, name
    return m.group(1).replace(" ", "")


def node(body: str):
    """화면의 계산 부분과 잔잔할 때 그림 부분을 꺼내 data.js · sim.js 와 함께 node 로 돌린다."""
    calc = SIM[SIM.index("// ---- 계산 ("):SIM.index("// ---- 계산 끝 ----")]
    calm = SIM[SIM.index("// ---- 잔잔할 때 그림 ("):SIM.index("// ---- 잔잔할 때 그림 끝 ----")]
    src = ("const fs = require('fs'); const w = {};\n"
           f"for (const f of [{json.dumps(str(DATA))}, {json.dumps(str(SIMJS))}]) new Function('window', fs.readFileSync(f, 'utf8'))(w);\n"
           "const D = w.SUMGIL_DATA, S = w.SUMGIL_SIM;\n" + calc + calm +
           "const C = { dir: 0, speed: 1, period: 'night' }, H = 2;\n"  # 밤 북풍 1m/s: 염색산단 둘레가 짙은 조건
           "const cellOf = (x, y) => Math.floor((y - GY0) / RES) * NX + Math.floor((x - GX0) / RES);\n" + body)
    r = subprocess.run([NODE, "-e", src], capture_output=True, text=True)
    if r.returncode:
        raise AssertionError(r.stderr[-2000:])
    return json.loads(r.stdout)


class RulesTest(unittest.TestCase):
    def test_same_values_as_first_screen(self):
        """잔잔한 기준과 고인 넓이·피어오르는 자리·연기 입자 값은 첫 화면 3D 지도와 같다(한쪽을 바꾸면 다른 쪽도)."""
        self.assertEqual(const(SIM, "CALM"), const(INDEX, "CARRY_CALM"))
        self.assertEqual(const(SIM, "CALM"), const(FORECAST, "CALM"))
        for name in ("VENT_GRID", "POOL_R", "RISE_R"):
            self.assertEqual(const(SIM, name), const(INDEX, name), name)
        for name in ("RISE_R", "RISE_PER", "NR", "RISE_K", "W8"):
            self.assertEqual(const(JS3D, name), const(INDEX, name), name)

    def test_calm_only_with_forecast_wind(self):
        """잔잔한지는 기상청 바람의 실제 풍속(ws)으로 가른다. 직접 고른 바람은 모두 CALM(0.3m/s) 이상이라 잔잔하지 않다."""
        self.assertIn("const calmOf = t => t.ws < CALM;", SIM)
        self.assertIn("ws: t.ws ?? t.speed", SIM)
        self.assertIn("ws: W.speed", SIM)
        speeds = [float(v) for v in re.findall(r"\[([\d.]+), \"", SIM[SIM.index("const SPEEDS"):].split("\n", 1)[0])]
        self.assertTrue(speeds and min(speeds) >= 0.3, speeds)

    def test_numbers_stay_drawing_changes(self):
        """잔잔해도 동 단계 숫자(이름표·표·요약)는 계산 그대로다. 평면과 3D 는 같은 고인 색 그림을 쓴다."""
        self.assertIn('const cf = calmOf(t) ? calmFrame(R, t, m.mode === "after" ? SC : null) : null;', SIM)  # 바꾼 뒤 지도만 바꾼 배출원 기준
        self.assertIn('if (view === "3d" && m.v3) m.v3.show(frame3d(m.mode, R, t, cf)); else drawMap(m, R, t, cf);', SIM)
        self.assertIn("const cells = cf ? cf.g : R.lv;", SIM)
        self.assertIn("lv: cf ? cf.g : R.lv, mode, zl: R.zl.map(disp)", SIM)
        self.assertIn("${z.name} ${disp(R.zl[i])}", SIM)  # 평면 지도 동 이름표는 계산한 동 단계
        self.assertEqual(SIM.count("calmFrame(R, t"), 3)   # 만드는 곳과 그리는 곳(drawView), 리포트 그림을 뜨는 곳(mapImgs, 2026-12-16 이건협 요청)뿐이다

    def test_3d_rises_only_while_calm(self):
        """3D 연기는 잔잔한 시각에만 보이고 그동안만 움직인다. 움직임 줄이기 설정이면 멈춘 모양이다. 나침반은 '잔잔'."""
        self.assertIn("rise: cf ? cf.vents : null", SIM)
        self.assertIn("setRise(riseList, f.ws, f.dir)", JS3D)
        self.assertIn("risePts.visible = riseN > 0;", JS3D)
        self.assertIn("if (riseN && !reduce) {", JS3D)
        self.assertIn('calmMark.setAttribute("display", f.calm ? "inline" : "none")', JS3D)
        self.assertIn('if (cf) { g.fillStyle = "#1d5a78";', SIM)  # 평면 지도 나침반도 '잔잔'

    def test_marked_and_explained(self):
        """잔잔한 시각에는 지도 위 글로 까닭을 알리고 '가정'으로 적는다. 그리지 않는 배출원(제3산단·서대구산단)도 밝힌다."""
        self.assertIn('id="calmNote"', SIM)
        self.assertIn("고인 색으로 그려요(가정)", SIM)
        self.assertIn("바람이 거의 없어요(${CALM}m/s 미만)", SIM)  # 기준 숫자는 계산과 같은 값(CALM)을 읽어 적는다
        for page in (SIM, JS3D):
            self.assertNotIn("0.5m/s 미만", page)  # 옛 기준(0.5m/s 미만)이 설명에 남지 않게
        self.assertIn("제3산단·서대구산단은 실제 자리가 없어 그리지 않아요", SIM)
        for w in ("무조건", "100%", "확실히", "보장"):
            self.assertFalse(w in JS3D, w)


@unittest.skipUnless(NODE, "node 가 없어 잔잔할 때 그림 확인을 건너뛴다")
class PaintTest(unittest.TestCase):
    def test_calm_threshold(self):
        out = node("console.log(JSON.stringify([0.2, 0.29, 0.3, 1].map(ws => calmOf({ ws }))))")
        self.assertEqual(out, [True, True, False, False])

    def test_vents_are_actual_sources_with_level_2_or_more(self):
        """피어오르는 자리는 실제 배출원(염색산단 공장·처리 시설·매립장) 가운데 그 칸 단계가 2 이상인 곳이고, 250m 칸마다 가장 짙은 한 곳이다."""
        out = node("""
const R = levelsOf(ouAt(C, H, null)), vents = calmVents(R.lv, SITES.map(() => 1), []);
const real = [...D.sources.map(([x, y]) => [x, y]), ...SITES.filter(s => s.kind === 'point').map(s => [s.x, s.y])];
const blockOf = (x, y) => `${Math.floor(x / VENT_GRID)},${Math.floor(y / VENT_GRID)}`, best = {};
real.forEach(([x, y]) => { const m = R.lv[cellOf(x, y)]; if (m >= 2) best[blockOf(x, y)] = Math.max(best[blockOf(x, y)] || 0, m); });
console.log(JSON.stringify({ n: vents.length,
  levelOk: vents.every(([x, y, m]) => m >= 2 && m === R.lv[cellOf(x, y)]),
  realOk: vents.every(([x, y]) => real.some(([a, b]) => a === x && b === y)),
  blocks: new Set(vents.map(([x, y]) => blockOf(x, y))).size, want: Object.keys(best).length,
  strongest: vents.every(([x, y, m]) => best[blockOf(x, y)] === m),
  noArea: !vents.some(([x, y]) => SITES.some(s => s.group === 'industry' && s.x === x && s.y === y)) }));""")
        self.assertGreater(out["n"], 0)
        self.assertTrue(out["levelOk"])
        self.assertTrue(out["realOk"])
        self.assertEqual(out["blocks"], out["n"])     # 한 칸에 한 곳
        self.assertEqual(out["n"], out["want"])       # 단계 2 이상인 배출원이 있는 칸마다 한 곳
        self.assertTrue(out["strongest"])
        self.assertTrue(out["noArea"])

    def test_switched_off_source_does_not_rise_and_moved_one_does(self):
        """끈(0%) 배출원 자리에서는 피어오르지 않는다. 옮긴 배출원은 새 자리에서 피어오른다(그 칸 단계가 2 이상이면)."""
        out = node("""
const j = SITES.findIndex(s => s.kind === 'point' && s.group === 'water'), s1 = SITES[j];
const run = sc => { const R = levelsOf(ouAt(C, H, sc)), f = SITES.map((_, k) => rate(sc.sites[k], H));
  return { R, vents: calmVents(R.lv, f, sc.adds.filter(n => runs(n, H) && n.emit > 0).map(n => [n.x, n.y])) }; };
const off = blank(); off.sites[j].on = 0;
const dyeOff = blank(); dyeOff.sites[0].on = 0;
const moved = blank(); moved.sites[j].on = 0; moved.adds.push({ x: 2827, y: 1950, emit: Math.round(s1.weight * OER), s: 0, e: 24, from: j });
const a = run(off), b = run(dyeOff), c = run(moved), base = run(blank());
const at = (v, x, y) => v.some(([p, q]) => p === x && q === y);
console.log(JSON.stringify({ baseHas: at(base.vents, s1.x, s1.y), offHas: at(a.vents, s1.x, s1.y),
  dyeLeft: b.vents.filter(([x, y]) => D.sources.some(([p, q]) => p === x && q === y)).length,
  newLv: c.R.lv[cellOf(2827, 1950)], newHas: at(c.vents, 2827, 1950), oldHas: at(c.vents, s1.x, s1.y) }));""")
        self.assertTrue(out["baseHas"])  # 처음에는 그 처리 시설에서 피어오른다
        self.assertFalse(out["offHas"])
        self.assertEqual(out["dyeLeft"], 0)
        self.assertGreaterEqual(out["newLv"], 2)
        self.assertTrue(out["newHas"])
        self.assertFalse(out["oldHas"])

    def test_frame_follows_scenario_like_calculation(self):
        """바꾼 뒤 그림은 계산(ouAt)과 같은 기준으로 내뿜는 배출원만 쓴다: 배출량 배율(조업 밖 배율 포함), 조업 중이고 배출량이 있는 새 배출원.
        바꾸기 전은 모든 배출원 100%, 새 배출원 없음. 같은 결과·같은 시각이면 같은 그림을 다시 쓰고, 다른 결과면 새로 만든다."""
        out = node("""
let got; const real = calmVents; calmVents = (lv, f, adds) => (got = { f, adds }, real(lv, f, adds));
const sc = blank(); sc.sites[1].on = 0; Object.assign(sc.sites[0], { s: 8, e: 18, off: 50 });  // 밤 2시: 염색산단은 조업 밖 50%
sc.adds.push({ x: 100, y: 200, emit: 500, s: 0, e: 24 }, { x: 300, y: 400, emit: 500, s: 10, e: 12 }, { x: 500, y: 600, emit: 0, s: 0, e: 24 });
const R0 = levelsOf(ouAt(C, H, null)), R1 = levelsOf(ouAt(C, H, sc)), t = { hour: H };
const a = calmFrame(R1, t, sc), after = got;
const b = calmFrame(R0, t, null), before = got; got = null;
const again = calmFrame(R0, t, null) === b && got === null, other = calmFrame(levelsOf(ouAt(C, H, null)), t, null) !== b;
console.log(JSON.stringify({ after, before, again, other, dyeLeft: a.vents.filter(([x, y]) => D.sources.some(([p, q]) => p === x && q === y)).length }));""")
        self.assertEqual(out["after"]["f"][:2], [0.5, 0])
        self.assertTrue(all(v == 1 for v in out["after"]["f"][2:]))
        self.assertEqual(out["after"]["adds"], [[100, 200]])  # 10~12시 새 배출원과 배출량 0 은 빠진다
        self.assertTrue(all(v == 1 for v in out["before"]["f"]))
        self.assertEqual(out["before"]["adds"], [])
        self.assertTrue(out["again"])
        self.assertTrue(out["other"])
        self.assertGreater(out["dyeLeft"], 0)  # 조업 밖 50% 라도 내뿜으면 피어오른다(그 칸 단계가 2 이상이면)

    def test_pool_shape(self):
        """고인 색: 가운데 단계 m, 반지름 250m × m/4 × 0.5 안에서 가장자리로 갈수록 m-2 까지, 자리 둘레 60m 안은 m, 그 밖은 칠하지 않는다."""
        out = node("""
const i0 = Math.floor(NY / 2) * NX + Math.floor(NX / 2), x = GX0 + (i0 % NX + 0.5) * RES, y = GY0 + (Math.floor(i0 / NX) + 0.5) * RES;
const ring = (m, k) => { const g = calmPaint([[x, y, m]]); return [0, 1, 2, 3, 4].map(d => g[i0 + d * k]); };
const g4 = calmPaint([[x, y, 4]]);
console.log(JSON.stringify({ m4: ring(4, 1), m4n: ring(4, NX), m2: ring(2, 1), m5: ring(5, 1), diag: g4[i0 + NX + 1],
  count4: g4.reduce((s, v) => s + (v > 0), 0), far: g4.reduce((s, v, c) => s + (v > 0 && Math.hypot((c % NX) - (i0 % NX), Math.floor(c / NX) - Math.floor(i0 / NX)) * RES > 125), 0) }));""")
        self.assertEqual(out["m4"], [4, 4, 3, 2, 0])   # 0·40·80·120·160m: 60m 안 4, 125m 밖 0
        self.assertEqual(out["m4n"], out["m4"])         # 남북도 같다
        self.assertEqual(out["diag"], 4)                # 대각선 57m 도 피어오르는 자리 안
        self.assertEqual(out["m2"], [2, 2, 0, 0, 0])    # 2단계는 62.5m 까지만
        self.assertEqual(out["m5"], [5, 5, 4, 3, 0])    # 5단계는 156m 까지
        self.assertEqual(out["far"], 0)
        self.assertGreater(out["count4"], 20)

    def test_flow_shape_removed_and_levels_untouched(self):
        """잔잔한 그림에는 흐름 모양이 없다: 칠한 칸은 모두 피어오르는 자리 가까이(156m 안)다. 계산한 칸 단계(R.lv)는 바꾸지 않는다."""
        out = node("""
const R = levelsOf(ouAt(C, H, null)), copy = Uint8Array.from(R.lv), vents = calmVents(R.lv, SITES.map(() => 1), []), g = calmPaint(vents);
let painted = 0, stray = 0, flowFar = 0;
for (let c = 0; c < NC; c++) {
  const x = GX0 + (c % NX + 0.5) * RES, y = GY0 + (Math.floor(c / NX) + 0.5) * RES, d = Math.min(...vents.map(([p, q]) => Math.hypot(p - x, q - y)));
  if (g[c]) { painted++; if (d > 157) stray++; }
  if (R.lv[c] >= 2 && d > 600) flowFar++;
}
console.log(JSON.stringify({ painted, stray, flowFar, same: R.lv.every((v, c) => v === copy[c]) }));""")
        self.assertGreater(out["painted"], 0)
        self.assertEqual(out["stray"], 0)
        self.assertGreater(out["flowFar"], 0)  # 흐름 그림에는 배출원에서 먼 칸도 짙은데, 잔잔한 그림에는 없다
        self.assertTrue(out["same"])


if __name__ == "__main__":
    unittest.main()

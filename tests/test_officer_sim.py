"""구청 "바람 조건 시뮬레이션" 화면(prototype/screens/officer-sim.html)의 약속을 본다.

- 고를 수 있는 모든 조건이 미리 계산한 결과(data.js)에 있다: 새로 계산하지 않는다.
- 담당자 로그인 확인, "가정" 표시, 저장·전송 없음, 사업장 이름 없음.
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
SIM = (ROOT / "prototype" / "screens" / "officer-sim.html").read_text(encoding="utf-8")
PUBLIC = (ROOT / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")
DATA = ROOT / "prototype" / "data" / "data.js"
NODE = shutil.which("node") or next((p for p in [os.path.expanduser("~/.local/node/bin/node")] if os.path.exists(p)), None)


def node(body: str):
    i = SIM.index("const simKey = ")
    helpers = SIM[i:SIM.index("let C = ", i)]
    src = (f"const fs = require('fs'); const w = {{}}; new Function('window', fs.readFileSync({json.dumps(str(DATA))}, 'utf8'))(w);\n"
           "const D = w.SUMGIL_DATA, NG = D.meta.n, L = D.meta.L;\n" + helpers + body)
    return json.loads(subprocess.run([NODE, "-e", src], capture_output=True, text=True, check=True).stdout)


@unittest.skipUnless(NODE, "node 가 없어 조건 확인을 건너뛴다")
class ScenarioTest(unittest.TestCase):
    def test_every_choice_has_precomputed_result(self):
        out = node("""
const miss = [], used = new Set();
for (const dir of D.dirs) for (const speed of [1, 2.5, 5]) for (const period of ["day", "night"])
  for (const e of ["1", ...(D.meta.emitNight || []).map(String)]) for (const b of [0, 1]) for (const t of [0, 1]) {
    const k = simKey({ dir, speed, period, e, b, t }); used.add(k);
    if (!D.frames[k] || !D.zoneLevels[k] || !D.zoneSources[k]) miss.push(k);
  }
console.log(JSON.stringify({ miss, used: used.size, all: Object.keys(D.frames).length }));""")
        self.assertEqual(out["miss"], [])
        self.assertEqual(out["used"], out["all"])  # 미리 계산한 결과를 모두 고를 수 있다

    def test_night_emission_only_at_night(self):
        out = node("console.log(JSON.stringify([simKey({dir:315,speed:1,period:'day',e:'1.5',b:1,t:1}), simKey({dir:315,speed:1,period:'night',e:'1.5',b:1,t:1}), simKey({dir:315,speed:1,period:'night',e:'1',b:1,t:1})]));")
        self.assertEqual(out, ["d315_s1.0_day_b1_t1", "d315_s1.0_night_b1_t1_e1.5", "d315_s1.0_night_b1_t1"])

    def test_frame_decodes_to_full_grid(self):
        out = node("const a = frame('d315_s1.0_night_b1_t1'); console.log(JSON.stringify([a.length, NG * NG, Math.max(...a) <= 5]));")
        self.assertEqual(out[:2], [out[1], out[1]])
        self.assertTrue(out[2])

    def test_base_matches_forecast_condition(self):
        self.assertIn('const BASE = { dir: 315, speed: 1, period: "day", e: "1", b: 1, t: 1 };', SIM)


class RulesTest(unittest.TestCase):
    def test_officer_login_required(self):
        self.assertIn('<html lang="ko" class="locked">', SIM)
        self.assertIn('fetch("/api/officer/me"', SIM)
        self.assertIn('location.replace("/screens/login.html?officer&need=officer")', SIM)

    def test_marked_as_assumption(self):
        self.assertIn("가정 · 시뮬레이션", SIM)
        self.assertIn("실제 예보가 아니며, 결과는 저장하지 않고 리포트에도 넣지 않아요", SIM)
        self.assertGreaterEqual(SIM.count('<span class="tag virt">가정</span>'), 3)

    def test_nothing_sent_or_saved(self):
        script = SIM[SIM.index('<script src="/data/data.js"></script>'):]
        self.assertNotIn("localStorage", script)
        self.assertNotIn("sessionStorage", script)
        self.assertIsNone(re.search(r"method:\s*\"(POST|PUT|PATCH|DELETE)\"", script))
        self.assertEqual(re.findall(r'fetch\("([^"]+)"', script), ["/wind.json"])

    def test_no_business_names_or_absolute_words(self):
        text = re.sub(r"<style>.*?</style>", "", SIM, flags=re.S)  # CSS 의 width: 100% 는 화면 문구가 아니다
        for w in ("무조건", "100%", "확실히", "보장", "의심 후보"):
            self.assertNotIn(w, text)

    def test_linked_from_officer_screen_and_back(self):
        self.assertIn('<a href="/screens/officer-sim.html">시뮬레이션</a>', PUBLIC)
        self.assertIn('<a href="/screens/public.html">구청 화면으로</a>', SIM)


if __name__ == "__main__":
    unittest.main()

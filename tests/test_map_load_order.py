"""3D 지도(prototype/index.html)가 자료를 받는 순서를 본다(화면 코드의 약속 확인).

- 둘레 지형(outer.bin)·바람(wind.json)·예보(/api/forecast)는 큰 자료 파일(data.js)보다 먼저 받기 시작한다.
- 지도 코드는 먼저 받은 응답을 쓰고, 없으면 전처럼 직접 받는다.
- 배출원별 농도(sim.js)는 화면을 막는 방식(document.write)으로 읽지 않고, 지도를 다 만든 뒤 받아 다시 그린다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import re
import unittest
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "prototype" / "index.html").read_text(encoding="utf-8")


class EarlyFetchTest(unittest.TestCase):
    def test_early_fetches_start_before_the_big_data_file(self):
        early = HTML.index("window.SUMGIL_EARLY = {")
        self.assertLess(HTML.index("window.SUMGIL_V ="), early)
        self.assertLess(early, HTML.index("data/data.js' + SUMGIL_V"))
        block = HTML[early:HTML.index("};", early)]
        for part in ('get("data/outer.bin" + SUMGIL_V)', 'get("wind.json"', 'get("/api/forecast"'):
            with self.subTest(part=part):
                self.assertIn(part, block)

    def test_early_skips_outer_when_asked_to_hide_it(self):
        block = HTML[HTML.index("window.SUMGIL_EARLY = {"):]
        self.assertIn("noouter", block[:block.index("};")])

    def test_map_uses_early_response_then_falls_back(self):
        for k, url in (("outer", 'fetch("data/outer.bin" + SUMGIL_V)'),
                       ("forecast", 'fetch("/api/forecast"'),
                       ("wind", 'fetch("wind.json"')):
            with self.subTest(k=k):
                self.assertRegex(HTML, rf'\(await early\("{k}"\)\) \|\| await {re.escape(url)}')

    def test_early_response_is_used_only_once(self):
        i = HTML.index("const early = async k =>")
        self.assertIn("E[k] = null", HTML[i:HTML.index("\n", i)])


class SimLaterTest(unittest.TestCase):
    def test_sim_is_not_blocking(self):
        self.assertNotIn("document.write('<script src=\"data/sim.js'", HTML)

    def test_sim_loads_after_the_map_and_redraws(self):
        i = HTML.index("(function loadSim() {")
        self.assertLess(HTML.index("loadFootprints(); loadOuterBuildings();"), i)
        body = HTML[i:HTML.index("})();", i)]
        self.assertIn('"data/sim.js" + SUMGIL_V', body)
        self.assertIn("el.async = true", body)
        self.assertIn("fitCache = {}; update();", body)


if __name__ == "__main__":
    unittest.main()

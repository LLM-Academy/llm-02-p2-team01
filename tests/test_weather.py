"""3D 지도 날씨 연출(prototype/weather.js) 테스트.

실행: .venv/bin/python -m unittest discover -s tests
계산 함수는 node 로 weather.js 를 직접 불러 확인한다. node 가 없는 컴퓨터에서는 그 부분만 건너뛴다.
지도(index.html)가 기상청 예보 값으로 날씨를 바꾸는지는 글자로 확인한다.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MOD = ROOT / "prototype" / "weather.js"
HTML = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")
SRC = MOD.read_text(encoding="utf-8")


def find_node():
    for c in (shutil.which("node"), str(Path.home() / ".local" / "node" / "bin" / "node")):
        if c and Path(c).exists():
            return c
    return None


NODE = find_node()


def run_js(expr):
    code = f"const m = await import({json.dumps(MOD.as_uri())}); console.log(JSON.stringify({expr}));"
    out = subprocess.run([NODE, "--input-type=module", "-e", code], capture_output=True, text=True, timeout=60)
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, "node 가 없어 weather.js 계산 테스트를 건너뛴다")
class WeatherMix(unittest.TestCase):
    def test_no_forecast_means_nothing_falls(self):
        # 예보가 없거나(지난 기록) 값이 비면 비·눈·구름을 지어내지 않는다
        for args in ("", "null, null", "undefined, undefined", "NaN, NaN"):
            mix = run_js(f"m.weatherMix({args})")
            self.assertEqual((mix["rain"], mix["snow"], mix["cover"], mix["dark"]), (0, 0, 0, 0), args)
        self.assertEqual(run_js("m.precipOf({})"), {"rain": 0, "snow": 0, "src": None})
        self.assertEqual(run_js('m.precipText({kind: "past", ws: 1})'), "")

    def test_forecast_amount_is_used_and_guess_only_when_missing(self):
        told = run_js('m.precipOf({kind: "fcst", pty: 1, pcp: 0.5})')
        self.assertEqual(told, {"rain": 0.5, "snow": 0, "src": "예보"})
        guess = run_js('m.precipOf({kind: "fcst", pty: 1})')
        self.assertEqual((guess["rain"], guess["src"]), (run_js("m.RATE_GUESS[1].rain"), "가정"))
        snow = run_js('m.precipOf({kind: "fcst", pty: 3, sno: 1.0, pcp: 0.5})')
        self.assertEqual((snow["rain"], snow["snow"], snow["src"]), (0, 1.0, "예보"))
        mixed = run_js('m.precipOf({kind: "fcst", pty: 2, pcp: 1, sno: 0.5})')
        self.assertEqual((mixed["rain"], mixed["snow"]), (1, 0.5))

    def test_now_row_uses_observed_rain(self):
        # 지금 칸은 관측소 실측. 0mm 면 예보에 비가 있어도 내리지 않는다
        self.assertEqual(run_js('m.precipOf({kind: "obs", pty: 1, rn: 1.5})'), {"rain": 1.5, "snow": 0, "src": "실측"})
        self.assertEqual(run_js('m.precipOf({kind: "obs", pty: 1, rn: 0})'), {"rain": 0, "snow": 0, "src": "실측"})
        self.assertEqual(run_js('m.precipText({kind: "obs", pty: 1, rn: 0})'), "관측소 실측 비 0mm")
        self.assertEqual(run_js('m.precipText({kind: "obs", pty: 1, rn: 0.5})'), "보슬비 1시간 0.5mm(지난 1시간 실측)")

    def test_rain_words_follow_kma_terms(self):
        words = run_js("[0.5, 1, 2.9, 3, 14.9, 15, 30].map(m.rainWord)")
        self.assertEqual(words, ["보슬비", "약한 비", "약한 비", "보통 비", "보통 비", "강한 비", "매우 강한 비"])

    def test_heavier_rain_falls_faster_with_bigger_drops(self):
        # Marshall·Palmer 빗방울 지름 → Atlas 끝 속도. 보슬비 약 3m/s, 장대비 약 6~7m/s. 눈(약 1m/s)보다 빠르다
        d = run_js("[0.5, 3, 15, 50].map(m.dropSize)")
        v = run_js("[0.5, 3, 15, 50].map(m.rainFall)")
        self.assertEqual(d, sorted(d)); self.assertEqual(v, sorted(v))
        self.assertAlmostEqual(d[1], 3.67 / (4.1 * 3 ** -0.21), places=6)
        self.assertTrue(2.5 < v[0] < 3.8, v[0])
        self.assertTrue(5.5 < v[3] < 7.5, v[3])
        self.assertGreater(v[0], run_js("m.SNOW_FALL"))

    def test_more_rain_means_more_streaks_and_darker_sky(self):
        light, mid, heavy = run_js("[0.5, 5, 40].map(r => m.weatherMix(1, 4, r, 0))")
        self.assertLess(light["rain"], mid["rain"]); self.assertLess(mid["rain"], heavy["rain"])
        self.assertLessEqual(heavy["rain"], 1)
        self.assertLess(light["dark"], heavy["dark"])
        self.assertLess(light["rainFall"], heavy["rainFall"])
        for x in (light, mid, heavy):
            self.assertGreater(x["cover"], 0.9)                     # 비가 오면 하늘이 거의 덮인다

    def test_cloud_cover_follows_sky_state(self):
        clear, many, overcast = run_js("[1, 3, 4].map(s => m.weatherMix(0, s).cover)")
        self.assertLess(clear, many)
        self.assertLess(many, overcast)

    def test_box_size_follows_the_camera_without_steps(self):
        # 확대·축소할 때 상자가 단계로 바뀌며 깜빡이지 않게, 카메라 거리를 끊김 없이 따른다(아주 가까울 때만 64m)
        sizes = run_js("[300, 301, 2000, 9000, 20].map(m.boxLevel)")
        self.assertEqual(sizes, [300, 301, 2000, 9000, 64])
        src = MOD.read_text(encoding="utf-8")
        self.assertNotIn("fade = 0", src)                      # 상자가 바뀔 때 흐렸다 켜지던 것을 없앴다
        self.assertIn("% OFF_PERIOD", src)                    # 떨어진 거리는 비율로 쌓는다
        self.assertEqual(run_js("m.SPEEDS.map(v => v * m.OFF_PERIOD % 1)"), [0, 0, 0])  # 나머지만 들고 있어도 자리가 이어진다

    def test_drift_follows_the_wind(self):
        # 바람이 동쪽으로 불면(x+) 옆으로 x+, 북쪽으로 불면(y+) 화면 좌표 z- 로 흐른다. 바람이 없으면 곧게 떨어진다
        self.assertEqual(run_js("m.driftOf(0, 0, 100, 7)"), [0, 0])
        east, north = run_js("[m.driftOf(3, 0, 100, 7), m.driftOf(0, 3, 100, 7)]")
        self.assertGreater(east[0], 0); self.assertEqual(east[1], 0)
        self.assertLess(north[1], 0)
        # 눈은 천천히 떨어져 같은 바람에 비보다 더 기운다
        rain, snow = run_js("[m.driftOf(3, 0, 100, 7)[0] / 100, m.driftOf(3, 0, 100, 1.2)[0] / 100]")
        self.assertGreater(snow, rain)

    def test_cloud_colors_are_darker_at_night_and_in_rain(self):
        day, night, storm = run_js('[m.cloudColors("day", 0), m.cloudColors("night", 0), m.cloudColors("day", 0.75)]')
        bright = lambda c: sum(c["lit"])
        self.assertGreater(bright(day), bright(night))
        self.assertGreater(bright(day), bright(storm))
        for c in (day, night, storm):
            for v in c["lit"] + c["shade"]:
                self.assertTrue(0 <= v <= 1)


class MapUsesForecastWeather(unittest.TestCase):
    def test_map_loads_weather_module(self):
        self.assertRegex(HTML, r'import \{ createWeather[^}]*\} from "/weather\.js";')

    def test_sky_change_sets_weather_from_forecast(self):
        # 보고 있는 시각의 강수 형태·하늘 상태(applySky 의 pty, sky)로 날씨를 정한다
        body = HTML[HTML.index("function applySky("):]
        body = body[:body.index("\n}\n")]
        self.assertRegex(body, r"weather\.set\(\{\s*pty,\s*sky,")

    def test_weather_moves_every_frame_with_the_wind(self):
        loop = HTML[HTML.index("function loop(now)"):]
        loop = loop[:loop.index("requestAnimationFrame(loop)")]
        self.assertIn("weather.tick(dt, wind)", loop)

    def test_reduced_motion_and_small_screens_are_respected(self):
        call = re.search(r"createWeather\(THREE, \{[^}]*\}\)", HTML)
        self.assertIsNotNone(call)
        self.assertIn("prefers-reduced-motion: reduce", call.group(0))
        self.assertIn("mobile:", call.group(0))
        self.assertIn("if (!reduced) time += dt", SRC)  # 움직임 줄이기: 내리는 모습을 멈춘다

    def test_debug_switch_only_on_own_computer(self):
        line = next(l for l in HTML.splitlines() if "window.SUMGIL_WX" in l)
        self.assertIn("localhost|127\\.0\\.0\\.1", line)

    def test_no_made_up_amounts(self):
        # 강수량은 받지 않으므로 굵기·양은 '가정'이라고 적고, 쌓인 눈·젖은 길은 그리지 않는다
        head = SRC[:SRC.index("export const PTY_NAME")]
        self.assertIn("가정", head)
        self.assertIn("그리지 않는다", head)
        self.assertIn("Marshall", head)   # 빠르기 근거
        self.assertIn("Atlas", head)

    def test_weather_amount_reaches_the_map(self):
        self.assertIn("applySky(hh, mo, cur.sky, cur.pty, cur)", HTML)
        self.assertIn("precipOf(row)", HTML)
        self.assertIn("precipText(cur)", HTML)


if __name__ == "__main__":
    unittest.main()

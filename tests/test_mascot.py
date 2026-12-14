"""제보 자리 캐릭터 연출(prototype/mascot.js) 테스트.

실행: .venv/bin/python -m unittest discover -s tests
상황 고르기 규칙은 node 로 mascot.js 를 직접 불러 확인한다. node 가 없는 컴퓨터에서는 그 테스트만 건너뛴다.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MASCOT = ROOT / "prototype" / "mascot.js"
POSES = ["wave", "idle", "blow", "thank", "pop"]


def find_node():
    for c in (shutil.which("node"), str(Path.home() / ".local" / "node" / "bin" / "node")):
        if c and Path(c).exists():
            return c
    return None


NODE = find_node()


def run_js(expr):
    """mascot.js 를 불러 m 으로 두고 expr 의 값을 JSON 으로 돌려받는다."""
    code = (
        f"import({json.dumps(MASCOT.as_uri())}).then(m => {{"
        f" process.stdout.write(JSON.stringify({expr})); }});"
    )
    out = subprocess.run([NODE, "--input-type=module", "-e", code], capture_output=True, text=True, timeout=30)
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, "node 가 없어 mascot.js 규칙 테스트를 건너뛴다")
class PickScene(unittest.TestCase):
    def pick(self, **kw):
        return run_js(f"m.pickScene({json.dumps(kw)})")

    def test_reflected_now_blows_even_where_flow_passes(self):
        r = self.pick(reflectedNow=True, flowHere=True, count=3)
        self.assertEqual((r["scene"], r["act"]), ("C", "blow"))
        self.assertEqual(r["text"], "제보로 악취 흐름을 반영했어요!")

    def test_flow_here_thanks_from_one_person(self):
        r = self.pick(flowHere=True, count=1)
        self.assertEqual((r["scene"], r["act"]), ("A", "thank"))
        self.assertEqual(r["text"], "예측한 흐름이 맞다고 알려 주셔서 고마워요!")

    def test_already_reflected_dong_thanks(self):
        self.assertEqual(self.pick(alreadyOn=True, count=4)["scene"], "A")

    def test_no_flow_shows_people_left(self):
        one, two = self.pick(count=1, need=3), self.pick(count=2, need=3)  # 사람 수 기준을 다시 늘려도 남은 수를 센다
        self.assertEqual((one["scene"], one["act"], one["left"]), ("B", "wave", 2))
        self.assertEqual(one["text"].replace("\u00a0", " "), "제보 받았어요. 30분 안에 이 동에서 2명이 더 알려 주면 흐름에 반영해요!")
        self.assertEqual(two["left"], 1)
        self.assertIn("1명이 더", two["text"])

    def test_held_or_full_but_not_reflected_does_not_count_down(self):
        for kw in ({"held": True, "count": 1}, {"count": 3}):
            r = self.pick(**kw)
            self.assertEqual(r["scene"], "B")
            self.assertNotIn("명이 더", r["text"])
            self.assertIn("확인한 뒤", r["text"])

    def test_old_smell_is_not_counted(self):
        r = self.pick(old=True, count=1)
        self.assertEqual(r["scene"], "B")
        self.assertIn("30분보다 전", r["text"])


@unittest.skipUnless(NODE, "node 가 없어 mascot.js 규칙 테스트를 건너뛴다")
class FlowAndPlan(unittest.TestCase):
    def test_flow_near_looks_one_cell_around(self):
        # 4×4 격자, 가운데 (1,1) 칸 둘레 한 칸 안에 3단계가 있다
        grid = [0] * 16
        grid[2 * 4 + 2] = 3
        self.assertEqual(run_js(f"m.flowNear({grid}, 4, 5)"), 3)
        self.assertEqual(run_js(f"m.flowNear({grid}, 4, 0)"), 0)
        self.assertEqual(run_js(f"m.flowNear({grid}, 4, 15, 0)"), 0)

    def test_flow_near_does_not_wrap_rows(self):
        grid = [0] * 16
        grid[4] = 4  # 둘째 줄 첫 칸: 첫째 줄 끝 칸(3)과 붙어 있지 않다
        self.assertEqual(run_js(f"m.flowNear({grid}, 4, 3)"), 0)

    def test_flow_near_on_a_wide_grid(self):
        # 가로 5칸 × 세로 2줄(계산 범위가 직사각형이 된 뒤의 격자 모양). 줄 수는 격자 길이에서 구한다
        grid = [0] * 10
        grid[1 * 5 + 4] = 2  # 둘째 줄 끝 칸
        self.assertEqual(run_js(f"m.flowNear({grid}, 5, 3)"), 2)   # 첫째 줄 넷째 칸과 대각선으로 붙어 있다
        self.assertEqual(run_js(f"m.flowNear({grid}, 5, 0)"), 0)
        self.assertEqual(run_js(f"m.flowNear({grid}, 5, 5)"), 0)   # 둘째 줄 첫 칸: 끝 칸과 줄을 넘어 이어지지 않는다

    def test_plan_order_and_lengths_follow_the_guide(self):
        for scene, act in (("A", "thank"), ("B", "wave"), ("C", "blow")):
            steps = run_js(f"m.plan({{ scene: {json.dumps(scene)}, act: {json.dumps(act)} }})")
            self.assertEqual([s["clip"] for s in steps], ["appear", act, "idle", "disappear"])
            self.assertEqual([s["pose"] for s in steps][1], {"thank": "thank", "wave": "wave", "blow": "blow"}[act])
        clip = run_js("m.CLIP")
        self.assertEqual(clip, {"appear": 0.6, "idle": 1.5, "wave": 1.0, "blow": 1.0, "thank": 1.2, "pop": 1.0, "disappear": 0.4})
        self.assertAlmostEqual(run_js('m.total({ scene: "B", act: "wave" })'), 5.0)

    def test_reflected_mine_uses_one_pose_for_every_step(self):
        # 반영된 내 제보: 새 그림 한 장으로 등장 → 콩콩 → 대기 → 퇴장
        steps = run_js('m.plan({ act: "pop", pose: "pop", hold: 2.6, repeat: 2 })')
        self.assertEqual([s["clip"] for s in steps], ["appear"] + ["pop", "idle"] * 2 + ["disappear"])
        self.assertEqual({s["pose"] for s in steps}, {"pop"})

    def test_reflected_mine_text(self):
        # 제보가 반영된 동 이름을 넣어 말한다. "악취 예보"가 줄바꿈으로 갈라지지 않게 붙임 빈칸을 쓴다. 보이는 글은 아래와 같다
        say = lambda arg: run_js(f"m.TEXT.mine({arg})").replace("\u00a0", " ")
        self.assertEqual(say('"비산동"'), "제보가 비산동 악취 예보에 반영됐어요!")
        self.assertEqual(say('"원대동3가"'), "제보가 원대동3가 악취 예보에 반영됐어요!")
        self.assertEqual(say("undefined"), "제보가 이 동네 악취 예보에 반영됐어요!")  # 동 이름을 모를 때

    def test_mine_spot_is_the_middle_of_reflected_spots(self):
        # 반영된 지 2시간 안인 내 제보의 동에서, 반영된 자리들의 가운데
        H = 3600e3
        rows = [{"status": "applied", "zone": "A", "handledAt": 10 * H}, {"status": "applied", "zone": "B", "handledAt": 11 * H},
                {"status": "pending", "zone": "C", "handledAt": 11.5 * H}]
        spots = {"A": [[35.0, 128.0]], "B": [[35.1, 128.5], [35.3, 128.7]], "C": [[36.0, 129.0]]}
        got = run_js(f"m.mineSpot({json.dumps(rows)}, {json.dumps(spots)}, {11.5 * H}, {2 * H})")
        self.assertEqual(got["zone"], "B")  # 가장 최근에 반영된 제보의 동. 반영 전(pending) 제보는 넣지 않는다
        self.assertAlmostEqual(got["lat"], 35.2); self.assertAlmostEqual(got["lon"], 128.6)

    def test_mine_spot_is_none_when_nothing_is_reflected(self):
        H = 3600e3
        row = {"status": "applied", "zone": "A", "handledAt": 10 * H}
        spots = {"A": [[35.0, 128.0]]}
        call = lambda rows, sp, now: run_js(f"m.mineSpot({json.dumps(rows)}, {json.dumps(sp)}, {now}, {2 * H})")
        self.assertIsNone(call([row], spots, 12 * H))        # 반영된 지 2시간이 지남
        self.assertIsNone(call([row], {}, 10.5 * H))         # 서버가 그 동의 반영된 자리를 주지 않음
        self.assertIsNone(call([row], {"B": [[1, 2]]}, 10.5 * H))
        self.assertIsNone(call([], spots, 10.5 * H))         # 내 제보가 없음
        self.assertIsNone(call(None, spots, 10.5 * H))       # 내 제보 목록을 아직 못 받음
        self.assertIsNotNone(call([row], spots, 11.9 * H))

    def test_reflected_mine_only_for_logged_in_account(self):
        html = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")
        i = html.index("async function sayMine()")
        body = html[i:html.index("\nfunction ", i)]
        self.assertIn("!EMBED && ACC.real && !mineShown", body)  # 끼워 넣은 지도와 로그인 전에는 나오지 않는다
        self.assertIn("ACC.mine = null; clearTimeout(mineTimer);", html)  # 로그아웃하면 내 제보 목록을 지운다

    def test_reflected_mine_follows_server_window(self):
        # 캐릭터가 나오는 시간은 서버가 반영된 자리를 내려 주는 시간(AHEAD)과 같아야 한다
        html = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")
        back = (ROOT / "backend" / "odor_reports.py").read_text(encoding="utf-8")
        hours = int(re.search(r"AHEAD, NEED = timedelta\(minutes=30\), timedelta\(hours=(\d+)\)", back).group(1))
        self.assertIn(f"const MINE_MS = {hours} * 3600e3;", html)

    def test_zone_act_follows_level(self):
        self.assertEqual(run_js("[0, 1, 2, 3, 4, 5].map(m.zoneAct)"), ["thank", "thank", "wave", "wave", "blow", "blow"])

    def test_repeat_plays_the_act_again(self):
        clips = [s["clip"] for s in run_js('m.plan({ act: "blow", hold: 1.6, repeat: 3 })')]
        self.assertEqual(clips, ["appear"] + ["blow", "idle"] * 3 + ["disappear"])

    def test_need_matches_progress_rule(self):
        progress = (ROOT / "prototype" / "progress.js").read_text(encoding="utf-8")
        self.assertEqual(run_js("m.NEED"), int(re.search(r"const MIN = (\d+);", progress).group(1)))


class Files(unittest.TestCase):
    def webp_size(self, path):
        b = path.read_bytes()
        self.assertEqual((b[:4], b[8:12]), (b"RIFF", b"WEBP"), path.name)
        self.assertEqual(b[12:16], b"VP8X", f"{path.name}: 투명 배경(VP8X+알파)이어야 한다")
        self.assertTrue(b[20] & 0x10, f"{path.name}: 알파가 없다")
        w = int.from_bytes(b[24:27], "little") + 1
        h = int.from_bytes(b[27:30], "little") + 1
        return w, h

    def test_pose_images_are_transparent_and_same_size(self):
        sizes = {n: self.webp_size(ROOT / "brand" / "mascot" / f"{n}.webp") for n in POSES}
        self.assertEqual(len(set(sizes.values())), 1, sizes)

    def test_module_ratio_matches_pose_images(self):
        # 그림을 바꾸면 mascot.js 의 가로/세로 비율도 같이 바꿔야 캐릭터가 찌그러지거나 작아지지 않는다
        w, h = self.webp_size(ROOT / "brand" / "mascot" / "idle.webp")
        m = re.search(r"const RATIO = (\d+) / (\d+);", MASCOT.read_text(encoding="utf-8"))
        self.assertEqual((int(m.group(1)), int(m.group(2))), (w, h))

    def test_map_does_not_use_the_old_character_image(self):
        # 3D 지도 캐릭터 연출은 탐정 마스코트만 쓴다. 옛 캐릭터 그림(brand/character.png)을 가리키지 않는다
        self.assertNotIn("/brand/character.png", MASCOT.read_text(encoding="utf-8"))
        self.assertTrue((ROOT / "brand" / "mascot" / "detective-intro.png").exists())  # 그림을 못 받을 때 쓰는 그림

    def test_guide_panel_keeps_its_own_pictures(self):
        # 왼쪽 안내 칸(index.html .guide)은 담당이 달라 3D 지도 포즈 그림과 따로 brand/mascot/guide/ 그림을 쓴다
        html = (ROOT / "prototype" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('src="/brand/mascot/${', html)
        self.assertIn('src="/brand/mascot/guide/${', html)
        for n in ("wave", "idle", "blow"):
            self.webp_size(ROOT / "brand" / "mascot" / "guide" / f"{n}.webp")

    def test_module_keeps_report_place_on_screen(self):
        # 제보 자리 좌표를 저장하거나 밖으로 보내지 않는다
        src = MASCOT.read_text(encoding="utf-8")
        for word in ("fetch(", "XMLHttpRequest", "sendBeacon", "localStorage", "sessionStorage", "postMessage", "console.log"):
            self.assertNotIn(word, src)

    def test_report_screen_sends_counted_values(self):
        src = (ROOT / "prototype" / "resident.js").read_text(encoding="utf-8")
        line = next(l for l in src.splitlines() if '"sumgil-reported"' in l)
        for key in ("zone: R.zone", "count: R.result.count", "reflected: R.result.now", "held", "old: R.result.old"):
            self.assertIn(key, line)
        self.assertIn("location.origin", line)


if __name__ == "__main__":
    unittest.main()

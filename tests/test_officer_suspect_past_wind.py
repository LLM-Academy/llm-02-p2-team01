"""구청 의심 구역 「후보 ○가 의심되던 시간」은 지난 실측 바람으로 시간마다 의심 후보를 다시 고른다(2026-12-16 이찬영 요청).

- 예전에는 지도 자료의 예시 밤(data.js timeline, 11/8 밤)을 썼다. 후보는 지금 바람으로 고르는데 막대는 다른 밤이라 역추적의 뜻과 맞지 않았다.
- 이제 /wind.json 의 past(기상청 종관 143) 가운데 지난 6시간과 지금 칸(AWS 846)을 쓴다. 바람 칸마다 suspects(t, z)로 의심 후보 3곳을 다시 고른다.
- 6시간은 서버가 그때 낸 예보를 남겨 두는 시간(backend/forecast.py PAST_H)이다. 더 앞 시간은 단계가 확산 계산뿐이라 쓰지 않는다(이찬영과 정함).
- 동이 냄새가 닿는(2단계 이상) 시간만 센다. 후보를 고르는 기준(REACH_LV)과 같다.
- 단계는 그 시각에 낸 서버 예보(/api/forecast past, 구청은 base_risk)이고, 남아 있지 않으면 확산 계산 단계(lvOf → diffLv)다.
- 바람 자료가 없으면 가상 자료를 만들지 않고 「자료 없음」이다.
"""
import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parent.parent / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")
NODE = shutil.which("node") or next((p for p in [os.path.expanduser("~/.local/node/bin/node")] if os.path.exists(p)), None)


def body(name):
    m = re.search(r"\nfunction " + re.escape(name) + r"\(.*?\n}\n", PAGE, re.S)
    return m.group(0)


def line(name):
    m = re.search(r"\nconst " + re.escape(name) + r" = .*?;\n", PAGE, re.S)
    return m.group(0)


class SourceTest(unittest.TestCase):
    def test_card_uses_past_wind_not_the_sample_night(self):
        b = body("histCard")
        self.assertIn("const rows = windRows();", b)
        self.assertIn("const hist = rows.map(tt => {", b)
        self.assertIn("suspects(tt, q).some(x => x.id === c.id)", b)  # 바람 칸마다 후보를 다시 고른다
        # 세는 기준은 후보를 고르는 기준과 같은 2단계(냄새가 닿는 동)다. 3단계만 세면 약한 날 지금 꼽힌 후보도 늘 0시간이었다
        self.assertIn("lvWas(tt, q.id) >= REACH_LV && suspects(tt, q)", b)
        self.assertNotIn(">= WATCH", b)
        self.assertNotIn("D.timeline", b)
        self.assertNotIn("timelineTitle", b)
        self.assertIn("자료 없음 · 기상청 지난 바람을 받지 못했어요.", b)

    def test_forecast_keeps_past_levels(self):
        self.assertIn("past: Object.fromEntries((z.past || []).map(h => [+H.format(new Date(h.target_at)), h.base_risk != null ? h.base_risk : h.risk]))", PAGE)

    def test_inspection_card_removed(self):
        # 사업장별 점검 자료가 없어 「과거 점검 이력」 카드는 뺐다(2026-12-16 이찬영 요청)
        self.assertNotIn("inspectCard", PAGE)
        self.assertNotIn("과거 점검 이력", PAGE)

    def test_note_names_the_wind_source(self):
        self.assertIn("바람 출처: 기상청(지금은 AWS 846 대구서구, 지난 시간은 종관 143 대구).", PAGE)


@unittest.skipUnless(NODE, "node 가 없어 화면 코드를 돌릴 수 없어요")
class RunTest(unittest.TestCase):
    """windRows · lvWas 를 화면 코드 그대로 돌려 본다."""

    def run_js(self, setup):
        code = line("HIST_H") + line("windRows") + line("lvWas")
        js = ("let live = null, FC = null;\nconst lvOf = (t, zid) => `lvOf:${t.hour}`;\n" + code + setup)
        return json.loads(subprocess.run([NODE, "-e", js], capture_output=True, text=True, check=True).stdout)

    def test_rows_are_past_then_now(self):
        out = self.run_js("""
live = { past: [1, 2, 3, 4, 5, 6, 7, 8, 9].map(hour => ({ hour, kind: "past" })), timeline: [{ hour: 10, kind: "obs" }, { hour: 11, kind: "fcst" }] };
const a = windRows().map(t => t.hour);  // 지난 9시간을 받아도 가까운 6시간만
live = { past: [{ hour: 5, kind: "past" }], timeline: [{ hour: 8, kind: "fcst" }] };  // 지금 실측이 없으면 쓰지 않는다
const b = windRows();
live = null;
console.log(JSON.stringify({ a, b, c: windRows() }));""")
        self.assertEqual(out, {"a": [4, 5, 6, 7, 8, 9, 10], "b": [], "c": []})

    def test_level_prefers_the_forecast_made_then(self):
        out = self.run_js("""
FC = { Z: { past: { 5: 4 } } };
console.log(JSON.stringify([lvWas({ hour: 5, kind: "past" }, "Z"), lvWas({ hour: 6, kind: "past" }, "Z"), lvWas({ hour: 7, kind: "obs" }, "Z"), lvWas({ hour: 5, kind: "past" }, "Y")]));""")
        # 그때 낸 예보가 있으면 그 단계, 없으면 확산 단계(lvOf), 지금 칸은 지도와 같은 lvOf
        self.assertEqual(out, [4, "lvOf:6", "lvOf:7", "lvOf:5"])


if __name__ == "__main__":
    unittest.main()

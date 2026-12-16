"""구청 의심 구역 「후보 역추적」(예전 「후보 ○가 의심되던 시간」)은 지난 실측 바람으로 시간마다 의심 후보를 다시 고른다(2026-12-16 이찬영 요청).

- 예전에는 지도 자료의 예시 밤(data.js timeline, 11/8 밤)을 썼다. 후보는 지금 바람으로 고르는데 막대는 다른 밤이라 역추적의 뜻과 맞지 않았다.
- 이제 /wind.json 의 past(기상청 종관 143) 가운데 지난 6시간과 지금 칸(AWS 846)을 쓴다. 바람 칸마다 suspects(t, z)로 의심 후보 3곳을 다시 고른다.
- 6시간은 서버가 그때 낸 예보를 남겨 두는 시간(backend/forecast.py PAST_H)이다. 더 앞 시간은 단계가 확산 계산뿐이라 쓰지 않는다(이찬영과 정함).
- 동이 냄새가 닿는(2단계 이상) 시간만 센다. 후보를 고르는 기준(REACH_LV)과 같다.
- 단계는 그 시각에 낸 서버 예보(/api/forecast past, 구청은 base_risk)이고, 남아 있지 않으면 확산 계산 단계(lvOf → diffLv)다.
- 바람 자료가 없으면 가상 자료를 만들지 않고 「자료 없음」이다.
- 그림은 꺾은선이다(2026-12-16 이찬영 요청, 예전 도넛 줄). 가로축 시간, 세로축 예측 냄새 비중, 선 하나가 지금 후보 A·B·C 하나다.
- 머리 오른쪽에는 「n시간 중 m시간」만 둔다(2026-12-16 이찬영 요청).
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
        self.assertIn("const hist = rows.map(tt => hourAt(tt, c, ctx, cands));", b)  # 바람 칸마다 한 시각
        d = body("hourAt")
        self.assertIn("suspects(tt, q).some(x => x.id === c.id)", d)  # 바람 칸마다 후보를 다시 고른다
        # 세는 기준은 후보를 고르는 기준과 같은 2단계(냄새가 닿는 동)다. 3단계만 세면 약한 날 지금 꼽힌 후보도 늘 0시간이었다
        self.assertIn("filter(q => lvWas(tt, q.id) >= REACH_LV)", d)
        self.assertNotIn(">= WATCH", b + d)
        # 몫은 표·지도와 같은 계산(전체면 냄새 닿는 동 평균 allShare, 동 하나면 candShare)
        self.assertIn("ctx.all ? allShare(tt, zz, x) : candShare(tt, ctx.z.id, x)", d)
        self.assertIn("ctx.all ? suspectsAll(tt, zz) : suspects(tt, ctx.z)", d)
        self.assertNotIn("D.timeline", b)
        self.assertNotIn("timelineTitle", b)
        self.assertIn("자료 없음 · 기상청 지난 바람을 받지 못했어요.", b)

    def test_forecast_keeps_past_levels(self):
        self.assertIn("past: Object.fromEntries((z.past || []).map(h => [+H.format(new Date(h.target_at)), h.base_risk != null ? h.base_risk : h.risk]))", PAGE)

    def test_inspection_card_removed(self):
        # 사업장별 점검 자료가 없어 「과거 점검 이력」 카드는 뺐다(2026-12-16 이찬영 요청)
        self.assertNotIn("inspectCard", PAGE)
        self.assertNotIn("과거 점검 이력", PAGE)

    def test_head_keeps_only_the_count(self):
        # 머리 오른쪽은 「n시간 중 m시간」만(2026-12-16 이찬영 요청). 「오늘 10시 ~ 지금 · 실측 바람」 글은 뺐다
        b = body("histCard")
        self.assertIn('${shd("후보 역추적", `<span class="note" title="후보 ${LETTER[sel]}가 의심 후보 3곳 안에 든 시간(지난 실측 바람)"><b>${n}시간 중 ${hits}시간</b></span>`)}', b)
        self.assertNotIn("~ 지금 · 실측 바람", b)
        self.assertNotIn("donut", PAGE)

    def test_note_removed_with_more(self):
        # 도넛 설명·바람 출처는 「자세히」와 함께 뺐다(2026-12-16 이찬영 요청)
        self.assertNotIn("const histNote", PAGE)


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


@unittest.skipUnless(NODE, "node 가 없어 화면 코드를 돌릴 수 없어요")
class LineTest(unittest.TestCase):
    """꺾은선(2026-12-16 이찬영 요청): lineSvg 를 화면 코드 그대로 그려 본다."""

    def draw(self, hist, sel=0, n_cands=3):
        stub = ('const RANKC = ["#d6423f", "#ee7b30", "#e0a21a"], LETTER = "ABC";\n'
                'const DIRNAME = { 90: "동" };\n'
                'const pctText = v => (v < 1 ? "1% 미만" : `${Math.round(v)}%`);\n'
                'const escH = t => String(t ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", \'"\': "&quot;" })[c]);\n')
        code = stub + re.search(r"\nconst RANKT = [^\n]*\n", PAGE).group(0) + body("lineSvg")
        cands = list(range(n_cands))
        js = code + f"console.log(JSON.stringify(lineSvg({json.dumps(hist)}, {json.dumps(cands)}, {sel}, {json.dumps(['t'] * len(hist))})));"
        return json.loads(subprocess.run([NODE, "-e", js], capture_output=True, text=True, check=True).stdout)

    @staticmethod
    def hour(h, vals, hit, kind="past"):
        return {"tt": {"hour": h, "kind": kind, "dir": 90, "ws": 3}, "vals": vals, "hit": hit}

    def test_selected_line_is_drawn_last_and_bold(self):
        svg = self.draw([self.hour(10, [47, 31, 21], True), self.hour(11, [40, 30, 20], False), self.hour(12, [47, 31, 21], True, "obs")], sel=0)
        paths = re.findall(r'<path d="[^"]+" fill="none" stroke="([^"]+)" stroke-width="(\d)"', svg)
        self.assertEqual(paths, [("#ee7b30", "2"), ("#e0a21a", "2"), ("#d6423f", "3")])  # 다른 후보 먼저, 고른 후보(A)를 맨 위에 굵게
        dots = re.findall(r'<circle cx="[\d.]+" cy="[\d.]+" r="4.5" fill="([^"]+)" stroke="#d6423f"', svg)
        self.assertEqual(dots, ["#d6423f", "#fff", "#d6423f"])  # 3곳 안이면 채운 점, 밖이면 빈 점
        self.assertIn(">47%</text>", svg)  # 고른 후보 점 위에 비중
        self.assertIn(">지금</text>", svg)
        self.assertNotIn("동풍", svg)  # 가로축 아래는 시각만, 바람은 마우스를 올리면(2026-12-16 이찬영 요청)
        self.assertEqual(svg.count('<rect class="col"'), 3)  # 시각마다 마우스를 올리면 설명

    def test_axis_top_rounds_up_to_20(self):
        svg = self.draw([self.hour(10, [47, 31, 21], True)])
        self.assertIn('<text class="ax" x="638" y="17.5" text-anchor="end">60%</text>', svg)  # 47 → 60, 세로축 숫자는 오른쪽 끝(2026-12-16 이찬영 요청)
        self.assertIn(">30%</text>", svg)
        self.assertIn(">0%</text>", svg)
        svg = self.draw([self.hour(10, [3, 2, 1], True)])
        self.assertIn(">20%</text>", svg)  # 가장 작아도 20%

    def test_no_reach_breaks_the_line(self):
        svg = self.draw([self.hour(10, [40, 30, 20], True), self.hour(11, None, False), self.hour(12, [40, 30, 20], True)], sel=1)
        sel_path = re.search(r'<path d="([^"]+)" fill="none" stroke="#ee7b30" stroke-width="3"', svg).group(1)
        self.assertEqual(sel_path.count("M"), 2)  # 냄새가 닿지 않은 시간에서 선을 끊는다
        self.assertNotIn("L", sel_path)
        self.assertEqual(svg.count('r="4.5"'), 2)  # 그 시간에는 점이 없다
        self.assertIn('class="hr off"', svg)

    def test_small_share_text(self):
        svg = self.draw([self.hour(10, [.4, 30, 20], False)], sel=0)
        self.assertIn(">&lt;1%</text>", svg)
        self.assertIn("fill:var(--sub)", svg)  # 3곳 밖이면 회색 글자


if __name__ == "__main__":
    unittest.main()

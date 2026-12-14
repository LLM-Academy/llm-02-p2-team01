"""구청 리포트 목록(prototype/screens/public.html 리포트 탭 왼쪽)의 약속을 본다(2026-12-14 이찬영 요청).

- 목록은 날짜별로 묶어 접는다: 현황은 작성한 날(한국 날짜), 주간은 그 주가 든 달. 새것이 먼저다.
- 맨 위 묶음과 지금 보는 리포트의 묶음만 처음에 펼친다. 담당자가 펴고 접은 것은 다시 그려도 기억한다.
- 화면 폭이 좁아도 글자가 칸 밖으로 나가거나 한 글자씩 꺾이지 않는다(기간·범위 줄은 줄을 바꾸고, 좁은 화면의 정보 표는 두 칸씩 쌓는다).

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
PAGE = (ROOT / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")
NODE = shutil.which("node") or next((p for p in [os.path.expanduser("~/.local/node/bin/node")] if os.path.exists(p)), None)


def grab(pattern: str) -> str:
    m = re.search(pattern, PAGE, flags=re.S | re.M)
    assert m, pattern
    return m.group(0)


def groups(reports, wk, today_ms):
    """화면의 repGroups 를 그대로 node 로 돌린다. 오늘은 today_ms 로 고정한다."""
    src = "\n".join([
        grab(r"^const kp = d => .*?;$"),
        grab(r"^const isoDay = .*?;"),
        grab(r"^function repGroups\(list, wk\) \{.*?^\}"),
    ]).replace("const isoDay = (ms = Date.now())", f"const isoDay = (ms = {today_ms})")
    src += f"\nconsole.log(JSON.stringify(repGroups({json.dumps(reports)}, {json.dumps(wk)}).map(g => [g.key, g.label, g.items.map(([r, i]) => [r.id, i])])));"
    return json.loads(subprocess.run([NODE, "-e", src], capture_output=True, text=True, check=True).stdout)


TODAY = 1797224400000  # 2026-12-14 14:00 KST


@unittest.skipUnless(NODE, "node 가 없어요")
class GroupTest(unittest.TestCase):
    def test_current_reports_grouped_by_written_day_in_kst(self):
        reps = [
            {"id": "a", "created_at": "2026-12-14T05:20:00Z"},
            {"id": "b", "created_at": "2026-12-13T14:36:00Z"},  # 한국 12월 13일 23:36
            {"id": "c", "created_at": "2026-12-13T15:10:00Z"},  # 한국 12월 14일 00:10 → 오늘 묶음
            {"id": "d", "created_at": "2026-12-12T07:07:00Z"},
        ]
        out = groups(reps, False, TODAY)
        self.assertEqual(out, [
            ["2026-12-14", "12월 14일 · 오늘", [["a", 0], ["c", 2]]],
            ["2026-12-13", "12월 13일", [["b", 1]]],
            ["2026-12-12", "12월 12일", [["d", 3]]],
        ])

    def test_weekly_reports_grouped_by_month_of_the_week(self):
        reps = [
            {"id": "w1", "period_start": "2026-12-07T00:00:00+09:00"},
            {"id": "w2", "period_start": "2026-11-30T00:00:00+09:00"},  # 목요일이 12월 3일 → 12월
            {"id": "w3", "period_start": "2026-11-23T00:00:00+09:00"},
        ]
        self.assertEqual(groups(reps, True, TODAY), [
            ["2026-12", "12월", [["w1", 0], ["w2", 1]]],
            ["2026-11", "11월", [["w3", 2]]],
        ])

    def test_other_year_shows_year(self):
        out = groups([{"id": "x", "created_at": "2025-12-31T03:00:00Z"}], False, TODAY)
        self.assertEqual(out[0][1], "2025년 12월 31일")


class ListMarkupTest(unittest.TestCase):
    def test_groups_are_details_and_open_rule(self):
        self.assertIn('<details class="rg" data-rg="${escH(g.key)}"${open ? " open" : ""}>', PAGE)
        self.assertIn("R_OPEN[g.key] ?? (gi === 0 || g.items.some(([r]) => r === sel))", PAGE)
        self.assertIn('R_OPEN[sm.parentElement.dataset.rg] = !sm.parentElement.open', PAGE)  # 담당자가 직접 펴고 접은 것만 기억

    def test_item_text_wraps_and_badge_does_not_shrink(self):
        self.assertIn(".rlist button[data-rep] > span { flex: 1; min-width: 0; }", PAGE)
        self.assertIn("white-space: normal; overflow-wrap: anywhere;", PAGE)
        self.assertIn(".rlist button[data-rep] > small { flex: none;", PAGE)

    def test_item_reads_title_and_written_time_for_screen_readers(self):
        # 현황은 리포트 제목, 그 아래 작은 글씨로 작성 일시(2026-12-14 이찬영 요청). 화면 읽기 프로그램도 둘 다 읽는다
        self.assertIn('const t = wk ? weekLabel(r) : escH(repTitle(r)), when = wk ? "" : `${mdhm(r.created_at)} 작성`', PAGE)
        self.assertIn('aria-label="${t}${when ? ` · ${when}` : ""}${last ? " · 최근" : ""}"', PAGE)
        self.assertIn("`<span>${t}${when ? `<small>${when}</small>` : \"\"}</span>", PAGE)

    def test_narrow_screen_report_head_and_meta_table(self):
        self.assertIn(".dochead .r .btn { white-space: nowrap; }", PAGE)
        narrow = grab(r"@media screen and \(max-width: 640px\) \{.*?\n  \}")
        self.assertIn(".dmeta tr { display: grid; grid-template-columns: 90px minmax(0, 1fr); }", narrow)


class LoadAfterLoginTest(unittest.TestCase):
    """주소로 리포트 탭을 바로 열어도(?view=weekly, 시뮬레이션 화면의 탭 줄) 목록을 불러온다(2026-12-14 이찬영 확인).
    첫 그리기가 로그인 확인보다 먼저라, 담당자 API 는 로그인 확인이 끝날 때까지 기다린다."""

    def test_login_check_is_a_promise(self):
        self.assertIn("window.OFFICER_READY = (async () => {", PAGE)

    def test_officer_api_waits_for_login(self):
        api = PAGE[PAGE.index("async function officerApi("):]
        api = api[:api.index("\n}\n")]
        self.assertLess(api.index("await window.OFFICER_READY;"), api.index("if (!OFFICER) return null;"))

    def test_direct_open_counts_like_tab_click(self):
        self.assertIn('render();\nif (S.view === "weekly") logUse("weekly");', PAGE)


if __name__ == "__main__":
    unittest.main()

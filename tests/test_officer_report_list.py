"""구청 리포트 목록(prototype/screens/public.html 리포트 탭 왼쪽)의 약속을 본다(2026-12-14 이찬영 요청).

- 처음에는 목록만 새것부터 쭉 나온다. 리포트를 누르면 목록 대신 그 리포트가 나온다(2026-12-16 이하영 요청).
- 쓰레기통을 누르면 체크박스가 나오고, 직접 작성한 리포트만 골라 한꺼번에 지운다. 일부를 못 지우면 그것만 남겨 알린다.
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


def delete(ids, fail):
    """화면의 doDelete 를 그대로 node 로 돌린다. fail 은 서버가 지우지 못한 번호."""
    src = grab(r"^const isLocal = .*?;$") + grab(r"^async function doDelete\(\) \{.*?^\}")
    js = f"""
const FAIL = {json.dumps(fail)}, node = {{ querySelector: () => node, focus() {{}}, close() {{ node.closed = true; }}, textContent: "", hidden: true }};
const $ = () => node, dlgBtns = () => {{}}, render = () => {{}}, toast = t => {{ node.toast = t; }}, LOCAL_KEY = "k", localReps = () => [{{ id: "local1" }}, {{ id: "local2" }}];
const kept = {{}}, sessionStorage = {{ setItem: (k, v) => {{ kept.v = JSON.parse(v); }} }};
const officerApi = async (u, m) => (FAIL.includes(u.split("/").pop()) ? null : {{ ok: true }});
let DEL = {json.dumps(ids)}, CUR = null, REPORTS = [1, 2, 3].map(id => ({{ id }})); const S = {{ rdel: new Set(DEL), rep: null, picked: "1" }};
{src}
doDelete().then(() => console.log(JSON.stringify({{ left: REPORTS.map(r => r.id), del: DEL, rdel: S.rdel && [...S.rdel], picked: S.picked, closed: !!node.closed, kept: kept.v }})));"""
    return json.loads(subprocess.run([NODE, "-e", js], capture_output=True, text=True, encoding="utf-8", check=True).stdout)


@unittest.skipUnless(NODE, "node 가 없어요")
class DeleteManyTest(unittest.TestCase):
    def test_all_deleted(self):
        out = delete(["1", "3", "local1"], [])
        self.assertEqual(out, {"left": [2], "del": None, "rdel": None, "picked": None, "closed": True, "kept": [{"id": "local2"}]})

    def test_failed_one_stays_selected(self):
        out = delete(["1", "3"], ["3"])
        self.assertEqual((out["left"], out["del"], out["rdel"], out["closed"]), ([2, 3], ["3"], ["3"], False))


class ListMarkupTest(unittest.TestCase):
    def test_list_first_then_report_replaces_it(self):
        self.assertIn('cur = inList ? S.picked : S.rep;', PAGE)
        self.assertIn("(inList ? null : list[0])", PAGE)  # 목록에서는 저절로 고르지 않는다
        self.assertIn("data-rback", PAGE)
        self.assertIn("new Date(b.created_at) - new Date(a.created_at)", PAGE)

    def test_only_own_reports_can_be_checked(self):
        self.assertIn("const canDel = r => r.mine || r.local;", PAGE)
        self.assertIn('${canDel(r) ? "" : " disabled"}', PAGE)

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

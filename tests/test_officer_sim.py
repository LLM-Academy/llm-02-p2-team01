"""구청 "배출 변경 시뮬레이션" 화면(prototype/screens/public-sim.html)과 그 자료(prototype/data/sim.js)의 약속을 본다.

- 바꾸기 전 계산이 예보(data.js)와 같다: 배출원별로 나눠 둔 농도를 다시 더하면 같은 단계가 나온다.
- 배출량·조업 시간·새 배출원 계산이 배출량에 정비례한다(확산을 새로 계산하지 않는다).
- 담당자 로그인 확인, "가정" 표시, 「저장하기」를 누를 때만 전송, 사업장 이름 없음.
실행: .venv/bin/python -m unittest discover -s tests
"""
import csv
import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIM = (ROOT / "prototype" / "screens" / "public-sim.html").read_text(encoding="utf-8")
PUBLIC = (ROOT / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")
DATA = ROOT / "prototype" / "data" / "data.js"
SIMJS = ROOT / "prototype" / "data" / "sim.js"
NODE = shutil.which("node") or next((p for p in [os.path.expanduser("~/.local/node/bin/node")] if os.path.exists(p)), None)


def load(path: Path) -> dict:
    t = path.read_text(encoding="utf-8")
    return json.loads(t[t.index("{"):t.rindex("}") + 1])


def node(body: str):
    """화면의 계산 부분만 꺼내 data.js · sim.js 와 함께 node 로 돌린다."""
    calc = SIM[SIM.index("// ---- 계산 ("):SIM.index("// ---- 계산 끝 ----")]
    src = ("const fs = require('fs'); const w = {};\n"
           f"for (const f of [{json.dumps(str(DATA))}, {json.dumps(str(SIMJS))}]) new Function('window', fs.readFileSync(f, 'utf8'))(w);\n"
           "const D = w.SUMGIL_DATA, S = w.SUMGIL_SIM;\n" + calc + body)
    r = subprocess.run([NODE, "-e", src], capture_output=True, text=True)
    if r.returncode:
        raise AssertionError(r.stderr[-2000:])
    return json.loads(r.stdout)


CONDS = "const CONDS = []; for (const dir of D.dirs) for (const speed of D.speeds) for (const period of ['day', 'night']) CONDS.push({ dir, speed, period });\n"


@unittest.skipUnless(NODE, "node 가 없어 계산 확인을 건너뛴다")
class CalcTest(unittest.TestCase):
    def test_rows_show_short_names_only(self):
        """표의 줄에는 짧은 이름만 적는다(2026-12-16 윤가언 요청): 배출량·근거 글과 염색산단 조업 시간 근거(서구청 신고 수)는 뺐다."""
        self.assertIn('<div class="nm">${r.label}</div>', SIM)
        for w in ("DYE_HOURS", "DYE_SG", "basisOf", "tlsrc", "/data/parks.js", "서구청 신고"):
            self.assertNotIn(w, SIM)

    def test_before_equals_forecast(self):
        """바꾸기 전 = 예보: 64개 바람 조건 모두에서 칸 단계와 동 단계가 data.js 와 같다."""
        out = node(CONDS + """
const unrle = s => { const a = new Uint8Array(NC); let p = 0; for (const t of s.split(',')) { const n = parseInt(t.slice(1), 36); a.fill(t.charCodeAt(0) - 48, p, p + n); p += n; } return a; };
let cells = 0, zones = 0, n = 0;
for (const c of CONDS) {
  const k = condKey(c) + '_b1_t1', r = levelsOf(ouAt(c, 12, null)), f = unrle(D.frames[k]);
  for (let i = 0; i < NC; i++) if (r.lv[i] !== f[i]) cells++;
  S.zones.forEach((id, z) => { n++; if (r.zl[z] !== D.zoneLevels[k][id]) zones++; });
}
console.log(JSON.stringify({ cells, zones, n, conds: CONDS.length }));""")
        self.assertEqual(out["conds"], 64)
        self.assertEqual(out["zones"], 0)
        self.assertEqual(out["cells"], 0)

    def test_untouched_scenario_equals_before(self):
        out = node("""
const c = { dir: 315, speed: 1, period: 'night' }, a = ouAt(c, 3, null), b = ouAt(c, 3, blank());
let d = 0; for (let i = 0; i < NC; i++) if (a[i] !== b[i]) d++;
console.log(JSON.stringify(d));""")
        self.assertEqual(out, 0)

    def test_emission_is_linear(self):
        """배출량을 절반으로 하면 그 배출원 몫만 절반이 된다. 모두 0%면 냄새가 없다."""
        out = node("""
const c = { dir: 270, speed: 1, period: 'night' }, base = ouAt(c, 0, null), F = fieldsOf(condKey(c));
const half = blank(); half.sites[0].on = 50;
const h = ouAt(c, 0, half); let err = 0, sum = 0;
for (let i = 0; i < NC; i++) { err = Math.max(err, Math.abs(h[i] - (base[i] - 0.5 * F[0][i]))); sum += F[0][i]; }
const none = blank(); none.sites.forEach(o => { o.on = 0; });
console.log(JSON.stringify({ err, sum, none: Math.max(...levelsOf(ouAt(c, 0, none)).lv), zl: Math.max(...levelsOf(ouAt(c, 0, none)).zl) }));""")
        self.assertLess(out["err"], 1e-6)
        self.assertGreater(out["sum"], 1)
        self.assertEqual(out["none"], 0)
        self.assertEqual(out["zl"], 0)

    def test_operating_hours(self):
        """조업 시간: 시작부터 끝 전까지, 밤을 넘길 수 있고 0~24는 24시간. 조업 밖에는 '조업 밖' 비율."""
        out = node("""
const night = { s: 22, e: 6, on: 100, off: 20 }, day = { s: 6, e: 22, on: 80, off: 0 }, all = { s: 0, e: 24, on: 100, off: 0 };
const c = { dir: 0, speed: 1, period: 'night' }, sc = blank(); sc.sites.forEach(o => Object.assign(o, { s: 6, e: 22, on: 100, off: 0 }));
console.log(JSON.stringify({
  night: [23, 0, 5, 6, 12, 21].map(h => runs(night, h)), day: [5, 6, 21, 22].map(h => rate(day, h)), nightRate: [0, 12].map(h => rate(night, h)),
  all: [0, 12, 23].every(h => runs(all, h)), same: [0, 7, 23].every(h => runs({ s: 7, e: 7, on: 1, off: 0 }, h)),
  stop: Math.max(...levelsOf(ouAt(c, 23, sc)).lv), go: Math.max(...levelsOf(ouAt(c, 7, sc)).lv) }));""")
        self.assertEqual(out["night"], [True, True, True, False, False, False])
        self.assertEqual(out["day"], [0, 0.8, 0.8, 0])
        self.assertEqual(out["nightRate"], [1, 0.2])
        self.assertTrue(out["all"])
        self.assertTrue(out["same"])
        self.assertEqual(out["stop"], 0)   # 조업 밖 0%: 밤 11시에는 냄새가 없다
        self.assertGreaterEqual(out["go"], 2)

    def test_new_source_scales_and_blows_downwind(self):
        """새 배출원: 배출량에 정비례하고, 냄새는 바람이 불어 가는 쪽에 생긴다. 조업 밖이면 더하지 않는다."""
        out = node("""
const c = { dir: 270, speed: 2.5, period: 'day' }, base = ouAt(c, 12, null);  // 서풍 → 동쪽으로 간다
const run = emit => { const sc = blank(); sc.adds.push({ x: -1000, y: -2000, emit, s: 8, e: 18, from: null }); return sc; };
const add = (emit, h) => { const o = ouAt(c, h, run(emit)); let sum = 0, mx = 0, cx = 0; for (let i = 0; i < NC; i++) { const v = o[i] - base[i]; sum += v; cx += v * cellX(i); if (v > mx) mx = v; } return { sum, mx, cx: sum ? cx / sum : 0 }; };
const a = add(1000, 12), b = add(2000, 12), off = add(1000, 20);
console.log(JSON.stringify({ a, ratio: b.sum / a.sum, off: off.sum, kernels: Object.keys(S.kernels).length }));""")
        self.assertGreater(out["a"]["sum"], 0)
        self.assertAlmostEqual(out["ratio"], 2.0, places=6)
        self.assertGreater(out["a"]["cx"], -1000)  # 냄새 무게중심이 배출 자리보다 동쪽
        self.assertEqual(out["off"], 0)
        self.assertEqual(out["kernels"], 64)


class DataTest(unittest.TestCase):
    def setUp(self):
        self.S, self.D = load(SIMJS), load(DATA)

    def test_built_from_current_map_data(self):
        """data.js 를 다시 만들면 sim.js 도 다시 만들어야 한다(scripts/build_sim_fields.py)."""
        self.assertEqual(self.S["meta"]["dataGenerated"], self.D["meta"]["generated"])

    def test_every_wind_condition_and_site(self):
        keys = {f"d{d}_s{s}_{p}" for d in self.D["dirs"] for s in self.D["speeds"] for p in ("day", "night")}
        self.assertEqual(set(self.S["fields"]), keys)
        self.assertEqual(set(self.S["kernels"]), keys)
        self.assertTrue(all(len(v) == len(self.S["sites"]) for v in self.S["fields"].values()))
        self.assertEqual(self.S["zones"], [z["id"] for z in self.D["zones"]])

    def test_site_strength_matches_model_groups(self):
        for g in self.D["meta"]["groups"]:
            self.assertAlmostEqual(sum(s["weight"] for s in self.S["sites"] if s["group"] == g["id"]), g["weight"], places=3)
        self.assertEqual(self.S["meta"]["dyeOerKm3"], 25180)  # 대구시 2024 실태조사 염색산단 악취배출총량(천 OU·m³/분)

    def test_new_source_approximation_is_checked(self):
        """새 배출원 근사: 처리 시설을 같은 자리에 다시 놓았을 때 동 단계가 95% 이상 같아야 한다(빌드가 잰 값)."""
        c = self.S["meta"]["kernelCheck"]
        self.assertEqual(c["total"], c["sites"] * c["conds"] * len(self.S["zones"]))
        self.assertGreaterEqual(c["same"] / c["total"], 0.95)
        self.assertLess(c["off2"] / c["total"], 0.01)

    def test_no_business_names(self):
        """배출원은 종류와 동 이름으로만. 사업장·시설 이름은 자료에도 화면에도 넣지 않는다."""
        txt = SIMJS.read_text(encoding="utf-8")[:20000] + json.dumps(self.S["sites"], ensure_ascii=False) + SIM
        with open(ROOT / "data" / "processed" / "odor_sources_extra.csv", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                for part in re.split(r"[()]", row["name"]):
                    if part.strip():
                        self.assertNotIn(part.strip(), txt)


class RulesTest(unittest.TestCase):
    def test_officer_login_required(self):
        self.assertIn('<html lang="ko" class="locked">', SIM)
        self.assertIn('fetch("/api/officer/me"', SIM)
        self.assertIn('location.replace("/screens/login.html?officer&need=officer")', SIM)

    def test_marked_as_assumption(self):
        self.assertNotIn('class="tag virt"', SIM)  # 지도 위·칸 제목 옆·왼쪽 메뉴 아래 「가정」 표시는 뺐다(2026-12-16 윤가언 요청)
        self.assertIn("땅 높이 1.3배 · 건물은 상자 · 가정", (ROOT / "prototype" / "sim3d.js").read_text(encoding="utf-8"))  # 지도 오른쪽 아래 글

    def test_inputs_for_emission_hours_and_place(self):
        for w in ("조업 시간", "조업 중 배출량", "조업 밖 배출량", 'id="addBtn" aria-pressed="false">추가</button>', "천 OU·m³/분"):
            self.assertIn(w, SIM)

    def test_sent_only_when_saved(self):
        """서버로 보내는 것은 「저장하기」 → 이름 창 「저장」을 눌렀을 때 한 번(POST /api/officer/sims, 2026-12-16 윤가언 요청)뿐이다.
        보내기와 이 브라우저 기록(이름·리포트용 값)은 /simstore.js 가 맡고, 화면 스크립트는 직접 저장하지 않는다(2026-12-16 이건협 요청)."""
        script = SIM[SIM.index('<script src="/data/data.js"></script>'):]
        self.assertNotIn("localStorage", script)
        self.assertNotIn("sessionStorage", script)
        self.assertEqual(re.findall(r"method:\s*\"(POST|PUT|PATCH|DELETE)\"", script), [])
        self.assertEqual(re.findall(r'fetch\("([^"]+)"', script), ["/wind.json"])
        self.assertEqual(script.count("SimStore.save("), 1)
        self.assertLess(script.index('$("saveDlg").addEventListener("close"'), script.index("SimStore.save("))

    def test_no_absolute_words(self):
        text = re.sub(r"<style>.*?</style>", "", SIM, flags=re.S)  # CSS 의 width: 100% 는 화면 문구가 아니다
        text = text.replace("배출량 100%는 지금 예보에 쓰는 값", "").replace("(모든 배출원 100%, 24시간)", "")  # 배출량 비율 100%는 예측 단정이 아니다
        for w in ("무조건", "100%", "확실히", "보장", "의심 후보"):
            self.assertNotIn(w, text)

    def test_linked_from_officer_screen_and_back(self):
        # 구청 화면과 시뮬레이션 화면은 헤더에 같은 탭 줄을 둔다. 시뮬레이션에서 다른 탭을 누르면 구청 화면의 그 탭으로 간다
        self.assertIn('<a href="/screens/public-sim.html" aria-label="시뮬레이션">', PUBLIC)
        self.assertIn('<a href="/screens/public-sim.html" aria-current="page" aria-label="시뮬레이션">', SIM)
        for v in ("live", "suspect", "weekly"):
            self.assertIn(f'<a href="/screens/public.html?view={v}"', SIM)
            self.assertIn(f'data-view="{v}"', PUBLIC)
        self.assertIn('new URLSearchParams(location.search).get("view")', PUBLIC)

    def test_header_stays_fixed_and_menu_sits_inside_it(self):
        for page in (PUBLIC, SIM):
            head = page[page.index('<header class="top">'):page.index("</header>")]
            self.assertIn('<nav class="tabnav" aria-label="화면 고르기">', head)
            # 헤더는 스크롤해도 맨 위에 붙어 있고, 넓은 화면·좁은 화면 모두 높이가 같다(좁아져도 두꺼워지지 않는다)
            self.assertIn(".top { position: sticky; top: 0; z-index: 40; height: 60px;", page)
            self.assertIn("@media (max-width: 1024px)", page)
            # 좁은 화면: 세 줄 메뉴 단추는 떠 있지 않고 헤더 안(로그아웃 오른쪽)에 있으며, 단추가 헤더보다 낮다
            self.assertNotIn("position: fixed", page[page.index(".tabnav {"):page.index("@media (max-width: 560px)")])
            self.assertIn(".tabnav { order: 3; position: relative;", page)
            self.assertIn("width: 38px; height: 38px;", page)
            self.assertIn('class="menubtn" id="menuBtn" aria-expanded="false" aria-controls="tabMenu"', head)
            self.assertIn(".tabnav.open .seg { display: flex; }", page)
            self.assertIn('btn.setAttribute("aria-expanded", on)', page)
            self.assertIn('e.key === "Escape"', page)
            self.assertNotIn("requestAnimationFrame(step)", page)  # 헤더가 고정이라 따라오기 모션은 뺐다

    def test_big_and_small_menu_use_the_same_tab_names(self):
        # 넓은 화면의 탭 줄과 좁은 화면의 메뉴는 같은 단추라 이름이 같다(줄임 이름을 따로 두지 않는다)
        # 순서: 실시간 악취 현황 → 의심 구역 → 리포트 → 시뮬레이션(2026-12-14 이찬영 요청). 악취 예보 전망 탭은 없앴다(2026-12-15 윤가언 요청)
        # 「리포트」 밑에 「리포트 작성」·「리포트 목록」, 「시뮬레이션」 밑에 「시뮬레이션 실행」·「시뮬레이션 기록」(2026-12-16 이건협 요청)
        names = ["실시간 악취 현황", "의심 구역", "리포트", "시뮬레이션"]
        for key, page in (("PUBLIC", PUBLIC), ("SIM", SIM)):
            menu = page[page.index('<div class="seg" id="tabMenu">'):page.index("</nav>")]
            menu = re.sub(r'<span class="tchev" aria-hidden="true">▸</span>', "", menu)  # 밑에 메뉴가 있다는 꺾쇠
            groups = [re.findall(r'>([^<>]+)</(?:button|a)>', g) for g in re.findall(r'<span class="rsubnav"[^>]*>(.*?)</span>', menu)]
            self.assertEqual(groups, [["리포트 작성", "리포트 목록"], ["시뮬레이션 실행", "시뮬레이션 기록"]])  # 두 화면 모두 두 목록(누르면 펼친다)
            top = re.sub(r'<span class="rsubnav"[^>]*>.*?</span>', "", menu)
            self.assertEqual(re.findall(r'>([^<>]+)</(?:button|a)>', top), names)
            for n in names:
                self.assertIn(f'aria-label="{n}"', menu)  # 화면 읽기 프로그램도 같은 이름을 읽는다
            self.assertNotIn('class="ls"', menu)
            self.assertNotIn('class="lf"', menu)
        # 「시뮬레이션 기록」은 윤가언 님 기록 화면(public-sims.html)으로 간다. 그 화면도 같은 왼쪽 메뉴(누르면 밑 목록을 펼친다)를 쓴다(2026-12-16 이건협 요청)
        SIMS_PAGE = (ROOT / "prototype" / "screens" / "public-sims.html").read_text(encoding="utf-8")
        for page in (PUBLIC, SIM, SIMS_PAGE):
            self.assertIn('<a href="/screens/public-sims.html"', page[page.index('id="ssubnav"'):page.index("</nav>")])
            self.assertNotIn("?sub=list", page)
        menu = SIMS_PAGE[SIMS_PAGE.index('<div class="seg" id="tabMenu">'):SIMS_PAGE.index("</nav>")]
        groups = [re.findall(r'>([^<>]+)</a>', g) for g in re.findall(r'<span class="rsubnav"[^>]*>(.*?)</span>', menu)]
        self.assertEqual(groups, [["리포트 작성", "리포트 목록"], ["시뮬레이션 실행", "시뮬레이션 기록"]])
        self.assertIn('open(x.sub.hidden ? x.id : x.id === "rsubnav" ? "ssubnav" : null)', SIMS_PAGE)

    def test_no_folder_named_public_in_prototype(self):
        # 배포 서버(Vercel)는 public 이라는 이름의 폴더를 올리지 않아 그 안 화면이 404 가 됐다(2026-12-14, screens/public/sim.html).
        # 딸린 화면은 폴더 대신 이름 앞에 붙인다(public-sim.html)
        bad = [str(d.relative_to(ROOT)) for d in (ROOT / "prototype").rglob("public") if d.is_dir()]
        self.assertEqual(bad, [])
        self.assertTrue((ROOT / "prototype" / "screens" / "public-sim.html").exists())

    @unittest.skipUnless(NODE, "node 가 없어 계산 확인을 건너뛴다")
    def test_history_screen_lists_saved_runs(self):
        """시뮬레이션 기록(2026-12-16 윤가언 요청): 메뉴 「시뮬레이션 기록」 → public-sims.html. 저장한 것을 읽어 바람 · 바꾼 것 · 달라진 동을 보여 준다."""
        page = (ROOT / "prototype" / "screens" / "public-sims.html").read_text(encoding="utf-8")
        self.assertIn('<a href="/screens/public-sims.html" aria-current="page">시뮬레이션 기록</a>', page)
        self.assertIn('fetch("/api/officer/sims", { headers: { Authorization:', page)
        self.assertIn('<html lang="ko" class="locked">', page)  # 담당자 확인 전에는 보이지 않는다
        # 제목 줄과 고르기 · 정렬 · 삭제(2026-12-16 윤가언 요청)
        self.assertIn('<th><input type="checkbox" id="all" aria-label="전체 고르기"></th><th>저장 시간</th><th>바람</th><th>배출량 변경사항</th><th>결과</th>', page)
        self.assertIn('<div class="sort" id="sort" role="group" aria-label="정렬"><button type="button" aria-pressed="true">최신순</button><button type="button" data-old="1" aria-pressed="false">오래된 순</button></div>\n    <button class="btn" id="delBtn">삭제</button>', page)
        self.assertIn('fetch("/api/officer/sims/delete", { method: "POST"', page)
        self.assertLess(page.index("confirm(`고른 기록"), page.index('fetch("/api/officer/sims/delete"'))  # 지우기 전에 묻는다
        self.assertIn('.sort button[aria-pressed="true"] { font-weight: 700;', page)  # 고른 정렬이 굵다
        self.assertIn("table:not(.picking) th:first-child, table:not(.picking) td:first-child { display: none; }", page)  # 체크 박스는 「삭제」를 누른 뒤에만
        self.assertIn("if (!picking || !ids.length) { picking = !picking; return draw(); }", page)
        self.assertIn('$("delBtn").textContent = n ? `${n}개 삭제` : "삭제";', page)
        js = page[page.index("const esc ="):page.index("// 구청 담당자로")]
        run = {"id": 7, "created_at": "2026-12-16T03:00:00+00:00", "wind": {"mode": "fixed", "dir": 315, "speed": 1},
               "scenario": {"sites": [{"label": "염색산단 · 신고 악취배출업소 70곳", "s": 0, "e": 24, "on": 50, "off": 0},
                                      {"label": "매립장", "s": 9, "e": 18, "on": 100, "off": 0}, {"label": "<b>", "s": 0, "e": 24, "on": 100, "off": 0}],
                            "adds": [{"x": 1, "y": 2, "emit": 1000, "s": 0, "e": 24, "dong": "비산7동"}]},
               "result": {"zones": [{"name": "비산7동", "before": [2, 3], "after": [2, 2]}, {"name": "평리1동", "before": [1], "after": [1]}]}}
        r = subprocess.run([NODE, "-e", js + f"const r = {json.dumps(run, ensure_ascii=False)};"
                            "console.log(JSON.stringify([windText(r.wind), windText({mode:'fcst'}), changeText(r.scenario), diffText(r.result.zones), rowHtml(r), esc('<b>')]))"],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        wind, fcst, chg, diff, row, esc = json.loads(r.stdout)
        self.assertEqual((wind, fcst), ("북서풍 1m/s", "예보 바람"))
        self.assertEqual(chg, ["염색산단: 조업 중 배출량 50%", "매립장: 조업 9~18시, 조업 중 배출량 100%, 조업 밖 0%", "새 배출원: 비산7동, 조업 0~24시"])
        self.assertEqual(diff, ["비산7동 3→2단계"])  # 그대로인 동은 적지 않는다
        self.assertIn("2026년 12월 16일", row)  # 한국 시간
        self.assertIn('<tr><td><input type="checkbox" class="pick" value="7"', row)
        self.assertEqual(esc, "&lt;b&gt;")

if __name__ == "__main__":
    unittest.main()

"""시뮬레이션 저장과 리포트의 「시뮬레이션」 항목(2026-12-16 이건협 요청)의 약속을 본다.

- 시뮬레이션 화면(prototype/screens/public-sim.html): 「시뮬레이션 저장」은 바꾼 배출원·바람·동별 단계로 이름을 자동으로 지어 두고, 담당자가 고쳐 저장한다.
  왼쪽 메뉴 「시뮬레이션 기록」(?sub=list)에서 저장한 것을 보고, 「열기」로 그 입력값을 다시 연다.
- 기록(prototype/simstore.js)은 서버 /api/officer/sims 에 저장하고, 그 API 가 아직 없으면 이 브라우저(localStorage)에 대신 둔다.
- 리포트 작성(prototype/screens/public.html): 「시뮬레이션 기록」에서 고르면 리포트 끝에 「시뮬레이션 (가정)」 항목이 생기고, 고르지 않으면 넣지 않는다.
실행: .venv/bin/python -m unittest discover -s tests
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIM = (ROOT / "prototype" / "screens" / "public-sim.html").read_text(encoding="utf-8")
PUBLIC = (ROOT / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")
STORE = (ROOT / "prototype" / "simstore.js").read_text(encoding="utf-8")


def chunk(text: str, start: str, end: str) -> str:
    i = text.index(start)
    return text[i:text.index(end, i)]


class StoreTest(unittest.TestCase):
    def test_both_screens_load_the_store_with_officer_token(self):
        for page in (SIM, PUBLIC):
            self.assertIn('<script src="/simstore.js"></script>', page)
            self.assertIn("SimStore.setToken(async () =>", page)

    def test_server_first_then_this_browser(self):
        """서버 API 가 있으면 서버에, 없으면(404·405·닿지 않음) 이 브라우저에 저장한다. 목록은 둘을 합쳐 새것부터."""
        self.assertIn('API = "/api/officer/sims"', STORE)
        self.assertIn('const s = await call(API, "POST", { name, data });', STORE)
        self.assertIn("if (s && s.id != null) return s;", STORE)
        self.assertIn("return r.ok ? await r.json() : undefined;", STORE)
        self.assertIn("return [...(Array.isArray(s) ? s : []), ...mine].sort(newest);", STORE)
        self.assertIn('id: `local-${Date.now()}`', STORE)

    def test_no_resident_or_business_names_in_store(self):
        for w in ("주소", "제보", "사업장명", "phone", "email"):
            self.assertNotIn(w, STORE.split("(() => {", 1)[1])


class SimScreenTest(unittest.TestCase):
    def test_save_button_and_dialog_with_auto_name(self):
        self.assertIn('<button class="btn" id="saveBtn" type="button">시뮬레이션 저장</button>', SIM)
        self.assertIn('<dialog id="saveDlg" aria-labelledby="saveDlgT">', SIM)
        self.assertIn('$("saveName").value = autoName();', SIM)
        name = chunk(SIM, "function autoName() {", "\n}")
        for w in ("windName()", "changes()", "stripSum(BEFORE, AFTER)", "낮아진 동", "높아진 동", "배출원 그대로"):
            self.assertIn(w, name)

    def test_snapshot_has_wind_sources_dongs_and_input(self):
        snap = chunk(SIM, "function simSnap() {", "\n}")
        for w in ("wind", "sources", "dongs: ZONES.map((z, i) => ({ id: z.id, name: z.name, gu: z.gu, b: peak(BEFORE, i), a: peak(AFTER, i) }))", "input:"):
            self.assertIn(w, snap)
        self.assertIn("dongAt(mv.x, mv.y)", snap)  # 옮긴 자리는 동 이름으로
        self.assertNotIn("D.sources", snap)  # 사업장 자리 목록은 담지 않는다

    def test_records_view_from_left_menu(self):
        self.assertIn('<span class="rsubnav" id="ssubnav" role="group" aria-label="시뮬레이션 메뉴"><button type="button" data-ssub="run">시뮬레이션 실행</button><button type="button" data-ssub="list">시뮬레이션 기록</button></span>', SIM)
        self.assertIn('new URLSearchParams(location.search).get("sub") === "list"', SIM)
        self.assertIn('main[data-sub="run"] .listonly, main[data-sub="list"] .runonly', SIM)
        self.assertIn('data-ropen="${escT(r.id)}">열기</button>', SIM)
        self.assertIn("되돌릴 수 없어요.", SIM)  # 지우기는 한 번 묻는다

    def test_records_rest_3d_while_listing(self):
        self.assertIn('if (v === "list") { stopPlay(); MAPS.forEach(m => { if (m.v3) m.v3.pause(); }); renderRecs(); }', SIM)


class ReportTest(unittest.TestCase):
    def test_picker_is_last_step_and_optional(self):
        form = chunk(PUBLIC, "const formH = ", "const listH = ")
        self.assertLess(form.index("scopePicker()"), form.index("simPicker()"))
        self.assertLess(form.index("simPicker()"), form.index('data-act="make"'))
        pick = chunk(PUBLIC, "function simPicker() {", "\n}")
        self.assertIn('opt("", "선택 안 함")', pick)
        self.assertIn("시뮬레이션 목록 선택", pick)
        self.assertIn("고르지 않으면 넣지 않아요.", pick)

    def test_publish_sends_picked_sim_only(self):
        make = chunk(PUBLIC, "async function makeReport() {", "\n};")
        self.assertIn("const simRec = S.simPick != null ? (SIMS || []).find(r => String(r.id) === String(S.simPick)) : null;", make)
        self.assertIn("...tb, ...sim, ...(image ? { image } : {})", make)
        self.assertIn("if (CUR.rep && sim.sim && !repSim(CUR.rep)) SimStore.setReportSim(CUR.rep.id, sim.sim);", make)

    def test_sim_section_is_marked_as_assumption_with_dong_chips(self):
        part = chunk(PUBLIC, "function simPart(rep) {", "\n}")
        self.assertIn('h: "시뮬레이션 (가정)"', part)
        self.assertIn("if (!d || !Array.isArray(d.dongs)) return null;", part)  # 고르지 않았으면 항목이 없다
        self.assertIn("예보가 아닙니다", part)
        self.assertIn('class="simchips"', part)
        self.assertIn("${chip(z.a)}", part)
        self.assertIsNone(re.search(r"무조건|100%|확실히|보장", part))

    def test_excel_gets_sim_sheet(self):
        self.assertIn('name: "시뮬레이션(가정)"', PUBLIC)


if __name__ == "__main__":
    unittest.main()

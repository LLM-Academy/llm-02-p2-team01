"""구청 "배출 변경 시뮬레이션" 화면의 비교 배치(prototype/screens/public-sim.html, prototype/sim3d.js)의 약속을 본다.

- 바꾸기 전(왼쪽)·바꾼 뒤(오른쪽) 3D 지도를 나란히 두고, 바로 아래(예전 현황 자리)에 「바꿔 보기」를 둔다 (2026-12-15 이찬영 요청)
- 「배출량 바꾸기 →」·「동별 표로 이동 →」은 왼쪽 칸에 열리고, 오른쪽 바꾼 뒤 지도는 늘 보인다.
- 두 지도는 한쪽을 움직이면 다른 쪽도 같이 움직인다. 「2D | 3D」는 변경 후 지도 안에, 「저장하기」는 제목 줄 오른쪽에 둔다(2026-12-16 윤가언 요청).
- 지도 아래는 왼쪽 바람, 오른쪽 배출량 바꾸기(왼쪽 「산단 3곳」 | 오른쪽 「처리 시설·매립장 3곳」, 수는 줄 수)이고 맨 아래에 「저장하기」를 둔다(2026-12-16 윤가언 요청).
  아래 「시뮬레이션」 카드(동 고르기 작은 지도·동별 시간별 단계 그래프·재생·동별 상세 보기)와 「옮기기」, 지도 위·칸 제목 옆 「가정」 표시는 뺐다.
  넓은 화면은 제목부터 「저장하기」까지 스크롤 없이 한 화면에 담는다.
  바람은 「직접 고르기」가 기본(앞)이고 풍향·풍속을 늘 펼쳐 둔다. 고른 동 한 줄 글은 두지 않는다.
실행: .venv/bin/python -m unittest discover -s tests
"""
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIM = (ROOT / "prototype" / "screens" / "public-sim.html").read_text(encoding="utf-8")
JS3D = (ROOT / "prototype" / "sim3d.js").read_text(encoding="utf-8")
NODE = shutil.which("node") or next((p for p in [os.path.expanduser("~/.local/node/bin/node")] if os.path.exists(p)), None)


def load(path: Path) -> dict:
    t = path.read_text(encoding="utf-8")
    return json.loads(t[t.index("{"):t.rindex("}") + 1])


class LayoutTest(unittest.TestCase):
    def test_save_then_two_maps_then_controls(self):
        """제목 줄 오른쪽 끝에 「저장하기」 → 변경 전(왼쪽)·변경 후(오른쪽) 지도를 나란히, 「2D | 3D」는 변경 후 지도 안 오른쪽 위
        → 바로 아래 왼쪽은 「바람 변경」, 오른쪽은 늘 펼친 「배출량 변경」(2026-12-16 윤가언 요청)."""
        order = ['class="titlerow"', 'id="saveBtn"', 'id="map_before"', 'id="map_after"', 'id="viewTab"', 'class="card wctl"', '<h2>바람 변경</h2>', 'id="windMode"',
                 'id="paneEdit"', '<h2 id="editTitle">배출량 변경</h2>', 'id="addBtn"', 'id="resetBtn"', 'id="siteTbl"', '</main>']
        at = [SIM.index(w) for w in order]
        self.assertEqual(at, sorted(at))
        after = SIM[SIM.index('<div class="mapwrap is3d" id="map_after">'):SIM.index('<p class="note" id="note3"')]
        self.assertIn('id="viewTab"', after)  # 변경 후 지도 칸 안
        self.assertIn("#viewTab { position: absolute; right: 8px; top: 8px; z-index: 3;", SIM)
        self.assertNotIn('class="savebar"', SIM)
        self.assertIn('const MAPS = ["before", "after"].map(mode =>', SIM)
        self.assertIn('title: after ? "변경 후" : "변경 전",', SIM)  # 지도 왼쪽 위 표
        self.assertIn('<button data-v="flat" aria-pressed="false">2D</button><button data-v="3d" aria-pressed="true">3D</button>', SIM)  # 처음은 3D
        self.assertIn(".mapstack { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 12px; }", SIM)
        for w in ('id="mapTab"', "setShow(", 'class="mapwrap is3d off"', 'id="toEdit"', 'id="editClose"'):  # 지도 탭과 배출량 바꾸기 여닫기는 없앴다
            self.assertNotIn(w, SIM)
        self.assertIn(".ov3.after .t { background: var(--up); }", SIM)

    def test_no_inset_and_no_home_button(self):
        """지도 왼쪽 아래 「염색산단 둘레」 작은 그림과 「처음 보기」 단추는 뺐다(2026-12-16 윤가언 요청)."""
        for w in ("inset: DYE", 'title: "염색산단 둘레"', ".in3", ".home3", "boxOf"):
            self.assertNotIn(w, SIM)
        for w in ('class="home3"', "처음 보기</button>"):
            self.assertNotIn(w, JS3D)
        self.assertIn("RESV = [ov3, cmpEl, inBox, scEl].filter(Boolean)", JS3D)

    def test_wind_notes_do_not_resize_the_maps(self):
        """「직접 고르기 | 예보 바람」을 바꿔도 지도 크기가 그대로다(2026-12-16 윤가언 요청): 바람 글은 칸 제목 옆에, 잔잔한 시각 안내는 화면 제목 줄에 한 줄로 둔다."""
        self.assertIn('<div class="whead"><h2>바람 변경</h2><p class="note" id="windNote">기상청 바람을 불러오고 있어요.</p></div>', SIM)
        self.assertIn('<p class="pickbar" id="pickNote" role="status" hidden></p><p class="note" id="calmNote" hidden></p>', SIM)
        self.assertIn(".titlerow #calmNote { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }", SIM)
        self.assertIn('$("calmNote").title = $("calmNote").textContent;', SIM)

    def test_lower_card_is_gone(self):
        """아래 「시뮬레이션」 카드는 뺐다(2026-12-16 윤가언 요청): 동 고르기 작은 지도, 동별 시간별 단계 그래프, 재생, 동별 상세 보기(동별 표).
        두 지도는 지금 시각(직접 고른 바람) 또는 맨 앞 시각(예보 바람)만 보여 준다."""
        for w in ('class="card ctl"', 'id="dongMap"', 'id="chart"', 'id="play"', 'id="toTbl"', 'id="paneTbl"', 'id="tbl"', 'id="scale"', 'id="chgNote"',
                  "renderChart", "renderDongMap", "renderTable", "stopPlay", "PLAY_MS", "setLeft(", "topSources"):
            self.assertNotIn(w, SIM)
        draw = SIM[SIM.index("function drawAll() {"):SIM.index("\n}", SIM.index("function drawAll() {"))]
        self.assertIn("const t = HOURS[sel];", draw)
        self.assertIn("MAPS.forEach(m => drawView(m, resOf(m), t));", draw)

    def test_no_summary_under_maps_and_no_selected_dong_line(self):
        """지도 아래 현황(바꾸기 전 현황·바꾼 뒤 현황)과 맨 위 고른 동 한 줄 글은 뺐다(2026-12-15 이찬영 요청). 그래프 위 요약 글과 점 설명도 뺐다(2026-12-16 윤가언 요청)."""
        for w in ('id="sumBefore"', 'id="sumAfter"', 'id="chgText"', "renderSums", "function sumAt", "function topZones", "TOPN",
                  'id="selNote"', "renderSel", "고르기 풀기", "현황의 동 카드", ".zc", 'id="tsum"', 'class="dleg"', "아직 바꾼 것이 없어요", "동마다 가장 높은 단계</small>", 'class="mleg"'):
            self.assertNotIn(w, SIM)

    def test_2d_3d_switches_both_maps(self):
        """「2D | 3D」는 두 지도를 함께 바꾼다. 2D 로 볼 때 3D 는 쉬고, 3D 를 열지 못했으면 3D 단추를 잠근다. 두 3D 지도는 같이 움직인다."""
        self.assertIn('MAPS.forEach(m => { m.wrap.classList.toggle("is3d", v === "3d"); if (m.v3) { if (v === "3d") m.v3.resume(); else m.v3.pause(); } });', SIM)
        self.assertIn('b.disabled = b.dataset.v === "3d" && !!v3err;', SIM)
        self.assertIn("a.v3.onView(v => b.v3.setView(v)); b.v3.onView(v => a.v3.setView(v));", SIM)

    def test_edit_panel_rows(self):
        """배출량 바꾸기: 한 줄에 배출원 · 조업 시간 · 조업 중 배출량. 「옮기기」와 「넓은 구역」 칸은 뺐다(2026-12-16 윤가언 요청). 바꾼 줄과 바꾼 수를 알려 준다."""
        self.assertIn("<span>${c.title} ${c.rows.length}곳</span><span>조업 시간</span><span>조업 중 배출량</span></div>", SIM)
        for w in (">옮기기</button>", 'class="dash"', "data-move", "옮긴 자리", "배출원 ${SITES.length}곳"):
            self.assertNotIn(w, SIM)
        self.assertIn(".erow.changed { background: var(--up-soft); }", SIM)
        self.assertIn('$("editCnt").textContent = n ? `${n}곳 바꿈` : "";', SIM)
        self.assertIn('id="resetBtn">초기화</button>', SIM)
        self.assertIn('$("siteTbl").innerHTML = COLS.map(c => `<div class="ecol">${col(c)}</div>`).join("");', SIM)  # 왼쪽 산단 | 오른쪽 처리 시설·매립장
        self.assertIn("#siteTbl { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 0 16px; align-items: start; }", SIM)
        self.assertIn(".erow .nm { word-break: keep-all; }", SIM)
        self.assertIn('id="addBtn" aria-pressed="false">추가</button>', SIM)
        self.assertIn('<div class="c-off"${always(o) ? " hidden" : ""}>', SIM)  # 하루 내내 조업이면 조업 밖 칸을 숨긴다
        self.assertIn('<h2 id="editTitle">배출량 변경</h2>', SIM)  # 제목 옆 「가정」 표시는 뺐다

    @unittest.skipUnless(NODE, "node 가 없어 배출원 줄 묶기 확인을 건너뛴다")
    def test_rows_grouped_by_kind(self):
        """배출원 표(2026-12-16 윤가언 요청): 왼쪽은 「산단 3곳」(염색산단 · 제3산단 · 서대구산단), 오른쪽은 「처리 시설·매립장 3곳」(매립장 · 음식물 처리 시설 ·
        한 줄로 묶은 하수·폐수 처리 시설). 제목의 수는 줄 수이고 줄에는 짧은 이름만 적는다. 묶은 줄을 바꾸면 그 줄의 배출원에 같은 값이 들어간다."""
        sites = load(ROOT / "prototype" / "data" / "sim.js")["sites"]
        part = SIM[SIM.index("const shortName = s =>"):SIM.index("\n", SIM.index("COLS.forEach(c => c.rows.forEach("))]
        js = f"const SITES = {json.dumps(sites, ensure_ascii=False)};\n{part}\n" \
             "console.log(JSON.stringify({ cols: COLS.map(c => [c.title, c.rows.map(r => [r.label, r.js])]), mates: MATES }));"
        r = subprocess.run([NODE, "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        out = json.loads(r.stdout)
        water = [j for j, t in enumerate(sites) if t["group"] == "water"]
        self.assertEqual(len(water), 3)
        self.assertEqual(out["cols"][0][0], "산단")
        self.assertEqual([n for n, _ in out["cols"][0][1]], ["염색산단", "제3산단", "서대구산단"])
        self.assertEqual(out["cols"][1][0], "처리 시설·매립장")
        self.assertEqual([n for n, _ in out["cols"][1][1]], ["매립장", "음식물 처리 시설", "하수·폐수 처리 시설"])
        self.assertEqual(out["cols"][1][1][2][1], water)
        self.assertEqual(sorted(j for c in out["cols"] for _, js in c[1] for j in js), list(range(len(sites))))  # 빠지거나 겹친 배출원이 없다
        self.assertEqual(out["mates"][str(water[1])], water)
        self.assertIn("MATES[j].forEach(k => { if (k !== j) Object.assign(SC.sites[k], SC.sites[j]); });", SIM)

    def test_save_button_posts_the_run(self):
        """제목 줄 오른쪽 「저장하기」(2026-12-16 윤가언 요청): 방금 바꾼 값까지 계산한 뒤 바람 · 바꾼 것 · 동별 단계(변경 전·후)를 담당자 로그인 표와 함께 보낸다.
        누르기 전에는 아무것도 보내지 않고, 결과는 단추 옆에 알린다."""
        # 저장하면 「저장하기」 바로 옆에 「저장했어요」가 1.5초 떴다가 사라진다. 누를 때 뜨던 다른 글은 두지 않는다(2026-12-16 윤가언 요청)
        self.assertIn('<p class="toast" id="toast" role="status" aria-live="polite"></p><button class="btn" id="saveBtn">저장하기</button></div>', SIM)
        self.assertIn('toast("저장했어요", true);', SIM)  # 체크가 그려지는 동그라미와 함께(체크 표시 후보 3)
        self.assertIn('el.innerHTML = (ok ? CHECK : "") + t;', SIM)
        self.assertIn("@keyframes ckdraw { to { stroke-dashoffset: 0; } }", SIM)
        for w in ('id="saveNote"', "저장하고 있어요", "시뮬레이션 기록에 저장했어요"):
            self.assertNotIn(w, SIM)
        self.assertIn('el.classList.remove("on"); el.textContent = ""; }, 1500); };', SIM)  # 1.5초 뒤 사라진다
        # 2026-12-16 이건협 요청: 누르면 이름 창이 먼저 뜨고, 「저장」을 누르면 /simstore.js 가 snapshot() 을 담당자 로그인 표와 함께 보낸다
        save = SIM[SIM.index('$("saveBtn").onclick = () => {'):SIM.index("\n});", SIM.index('$("saveDlg").addEventListener("close"'))]
        self.assertIn("clearTimeout(tm); compute();", save)
        self.assertIn("SimStore.save(name, data, snapshot())", save)
        self.assertIn("저장하지 못했어요. 잠시 뒤 다시 눌러 주세요.", save)
        self.assertIn("SimStore.setToken(async () => { await OFFICER_READY; return window.officerToken ? (await window.officerToken()) || null : null; });", SIM)
        store = (ROOT / "prototype" / "simstore.js").read_text(encoding="utf-8")
        self.assertIn("Authorization: `Bearer ${tk}`", store)
        self.assertIn('const s = body ? await call(API, "POST", body) : undefined;', store)
        snap = SIM[SIM.index("const snapshot = () => ({"):SIM.index("\n});", SIM.index("const snapshot = () => ({"))]
        for w in ("wind:", "sites: SITES.map((s, j) => ({ label: s.label, ...SC.sites[j] }))", "adds:", "hours:", "before: BEFORE.map(r => disp(r.zl[i]))", "after: AFTER.map(r => disp(r.zl[i]))"):
            self.assertIn(w, snap)
        self.assertEqual(SIM.count('method: "POST"'), 0)  # 보내기는 /simstore.js 한 곳

    def test_everything_fits_one_screen(self):
        """넓은 화면: 스크롤 없이 한 화면에 담는다(2026-12-16 윤가언 요청). 화면 높이를 main 이 다 쓰고, 지도가 남는 높이를 써 정사각형에 가깝게 커진다.
        그만큼 아래 카드는 낮춘다(풍향·풍속을 나란히, 줄 여백을 줄인다)."""
        self.assertIn(".maps { padding: 12px; container-type: inline-size; }", SIM)
        wide = SIM[SIM.index("  /* 넓은 화면: 스크롤 없이 한 화면에 담는다"):SIM.index("  .mapwrap canvas")]
        for w in ("@media (min-width: 1101px) {", "main { height: 100dvh; padding: 12px 24px; gap: 8px; grid-template-rows: auto minmax(176px, 1fr); }",
                  ".maps { display: flex; flex-direction: column; min-height: 0; }", ".mapstack { flex: 1 1 auto; min-height: 0; grid-template-rows: minmax(0, 1fr); }",
                  ".mapwrap { aspect-ratio: auto; }", ".wctl { --wcol: 320px; padding: 10px 16px; }", ".wbox { grid-template-columns: 164px minmax(0, 1fr); gap: 12px; margin-top: 6px; }",
                  ".wbox .compass { grid-template-rows: repeat(3, 30px); }", ".wbox #speed { grid-template-columns: minmax(0, 1fr); grid-auto-rows: 22px; }"):
            self.assertIn(w, wide)
        self.assertIn(".wctl { grid-template-columns: var(--wcol) minmax(0, 1fr); }", SIM)
        self.assertNotIn('class="maphead"', SIM)

    def test_narrow_screen_stacks(self):
        """좁은 화면은 두 지도를 한 줄로 쌓는다."""
        self.assertIn("@media (max-width: 1100px) { .mapstack { grid-template-columns: minmax(0, 1fr); } }", SIM)
        for w in ("ctlrow", 'id="strip"', 'id="hourNow"', "cgrid"):  # 예전 두 카드 줄 · 시간 띠 · 시각 줄 · 세 칸 틀
            self.assertNotIn(w, SIM)

    def test_no_notes_under_the_cards(self):
        """제목은 「시뮬레이션」만 두고, 맨 아래 가정 안내 띠와 「지도와 계산 설명」은 두지 않는다. 지도 위·칸 제목 옆 「가정」 표시도 뺐다(2026-12-16 윤가언 요청).
        왼쪽 메뉴 아래 「가정 · 시뮬레이션」도 뺐다. 가정이라는 것은 지도 오른쪽 아래 글에 남는다."""
        for w in ('class="footnote"', '지도와 계산 설명</h2>', 'id="sub"', 'id="legend3"', 'id="foot"', '<span class="tag virt">가정</span>'):
            self.assertNotIn(w, SIM)
        self.assertNotIn('<span class="tag virt">가정</span>', JS3D)
        self.assertNotIn("가정 · 시뮬레이션", SIM)
        self.assertIn("땅 높이 1.3배 · 건물은 상자 · 가정", JS3D)




class TwoMapsTest(unittest.TestCase):
    def test_maps_move_together(self):
        """한쪽 지도를 끌거나 확대하면 다른 쪽도 같은 자리로 맞춘다. 받은 자리는 되돌려 알리지 않아 서로 주고받으며 돌지 않는다."""
        self.assertIn("a.v3.onView(v => b.v3.setView(v)); b.v3.onView(v => a.v3.setView(v));", SIM)
        self.assertIn("onView(cb) { viewCb = cb; },", JS3D)
        self.assertIn("show, home, pickAt, selectZone, setView, getView, setPicking,", JS3D)
        setv = JS3D[JS3D.index("function setView(v) {"):JS3D.index("// ---- 작은 그림(inset)")]
        self.assertIn("camera.position.copy(v.p); controls.target.copy(v.t); controls.update();", setv)
        self.assertIn("vP.copy(camera.position); vT.copy(controls.target);", setv)
        self.assertNotIn("viewCb(", setv)
        self.assertIn("vP.copy(camera.position); vT.copy(controls.target); viewCb(getView());", JS3D)

    def test_outer_basemap_fills_the_frame(self):
        """계산 범위 밖 둘레는 첫 화면과 같은 대구 지도 그림(/data/context.webp)을 평평하게 깔아 칸을 채운다(2026-12-15 이찬영 요청).
        보여 주기만 하고 계산에는 쓰지 않는다. 그림을 받지 못하면 둘레 없이 그린다. 출처를 적던 맨 아래 설명은 뺐다(2026-12-16 윤가언 요청)."""
        self.assertIn('im.src = "/data/context.webp";', JS3D)
        self.assertIn("const CONTEXT_L = 28000", JS3D)
        self.assertIn("fShape.holes.push(", JS3D)  # 계산 범위(칸) 자리는 비우고 그 둘레만
        self.assertIn("if (!im) return;", JS3D)
        self.assertTrue((ROOT / "prototype" / "data" / "context.webp").exists())

    def test_compass_shows_wind_speed(self):
        """지도 왼쪽 위 나침반 아래에 그 시각 풍속을 적는다(잔잔한 시각은 실제 풍속)."""
        self.assertIn("spd: `${cf ? t.ws : t.speed} m/s`", SIM)
        self.assertIn('wsMark.textContent = f.spd || "";', JS3D)

    def test_map_box_never_scrolls_inside(self):
        """가장자리에 걸친 동 이름표가 지도 칸을 안쪽에서 밀어 올리지 않게, 지도 칸은 잘라 내기만 한다(overflow: clip)."""
        for sel in (".mapwrap {", ".v3 {"):
            rule = SIM[SIM.index("  " + sel):]
            self.assertIn("overflow: hidden; overflow: clip;", rule[:rule.index("}")])

    def test_labels_keep_clear_of_overlays(self):
        """동 이름표는 왼쪽 위 표·나침반, 아래쪽 설명 글을 피해 놓고, 지도 칸 밖으로 나가지 않는다."""
        self.assertIn("RESV = [ov3, cmpEl, inBox, scEl].filter(Boolean)", JS3D)
        self.assertIn("boxes = RESV.slice();", JS3D)


@unittest.skipUnless(NODE, "node 가 없어 이름 확인을 건너뛴다")
class NameTagTest(unittest.TestCase):
    def test_number_ended_names_get_a_dot_before_figures(self):
        """숫자로 끝나는 배출원 이름 뒤에 %나 시각을 바로 붙이면 '하수 처리 시설 1 0%'가 10%로 읽힌다. 가운뎃점을 넣는다."""
        part = SIM[SIM.index("const shortName = s =>"):SIM.index("\n", SIM.index("const tagName = s =>"))]
        labels = ["하수 처리 시설 1 · 비산7동", "음식물 처리 시설 · 상중이동", "염색산단 신고 악취배출업소 70곳", "제3산단(산단 안에 고르게 둔 가정)"]
        body = part + "\nconsole.log(JSON.stringify(" + json.dumps(labels, ensure_ascii=False) + ".map(label => tagName({ label }))));"
        r = subprocess.run([NODE, "-e", body], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertEqual(json.loads(r.stdout), ["하수 처리 시설 1 ·", "음식물 처리 시설", "염색산단", "제3산단"])
        self.assertIn("txt: `${tagName(s)} ${Math.round(f[j] * 100)}%`", SIM)  # 지도 위 주황 글자


class WindPickerTest(unittest.TestCase):
    def test_wind_picker_always_open_in_card(self):
        """바람: 「직접 고르기 | 예보 바람」 아래에 풍향·풍속을 늘 펼쳐 둔다(작은 창을 쓰지 않는다, 2026-12-15 이찬영 요청)."""
        self.assertIn('[["fixed", "직접 고르기"], ["fcst", "예보 바람"]]', SIM)
        ctl = SIM[SIM.index('<section class="card wctl"'):SIM.index('</main>')]
        box = ctl[ctl.index('<div class="wbox" id="windBox" role="group" aria-label="바람 직접 고르기"'):ctl.index('id="paneEdit"')]
        for w in ('id="dir"', 'id="speed"'):
            self.assertIn(w, box)
        for w in ('id="windPop"', 'id="windClose"', "closePop(", 'class="pop"', "WSEL"):
            self.assertNotIn(w, SIM)

    def test_wind_note_while_loading(self):
        """기상청 바람을 불러오는 동안은 '불러오고 있어요', 못 불러온 것이 정해진 뒤에만 '불러오지 못했어요'라고 적는다."""
        self.assertIn(': !live ? (ready ? "기상청 바람을 불러오지 못했어요." : "기상청 바람을 불러오고 있어요.") : "";', SIM)
    def test_picking_direction_or_speed_switches_to_fixed_wind(self):
        """예보 바람을 볼 때는 풍향·풍속을 고르지 않은 것으로 옅게 그리고, 누르면 직접 고른 바람으로 바꿔 다시 계산한다."""
        self.assertIn('$("windBox").classList.toggle("idle", !fixed);', SIM)
        self.assertIn('aria-pressed="${fixed && d === W.dir}"', SIM)
        self.assertIn('aria-pressed="${fixed && v === W.speed}"', SIM)
        self.assertIn('setMode("fixed"); wPicked = true; W.dir = +b.dataset.v; renderWind(); later();', SIM)
        self.assertIn('setMode("fixed"); wPicked = true; W.speed = +b.dataset.v; renderWind(); later();', SIM)
        self.assertIn('title="누르면 직접 고른 바람으로 봐요"', SIM)

    def test_wind_direction_and_speed_side_by_side(self):
        """카드가 너무 길지 않게 풍향(3×3)과 풍속(세 줄)을 나란히, 줄 높이를 맞춰 둔다(2026-12-15 이찬영: 세로가 너무 높음).
        「직접 고르기 | 예보 바람」은 둘을 합친 너비(140 + 10 + 92 = 242px)에 맞춘다. 칸이 좁아 풍속이 아래로 내려가면 한 줄로 놓는다."""
        self.assertIn(".wctl { --wcol: 242px; display: grid; gap: 16px; }", SIM)
        self.assertIn("#windMode { display: flex; width: 100%; max-width: var(--wcol); }", SIM)
        self.assertIn(".wbox .compass { grid-template-columns: repeat(3, minmax(0, 1fr)); }", SIM)  # 풍향은 3×3 칸, 「북풍」처럼 이름만(2026-12-16 윤가언 요청)
        self.assertIn("[315, 0, 45, 270, null, 90, 225, 180, 135].map(d => d == null", SIM)  # 가운데 칸은 화살표 자리
        self.assertIn(">${DIRNAME[d]}풍</button>", SIM)
        self.assertIn('<g transform="rotate(${W.dir + 180})">', SIM)  # 가운데 화살표는 바람이 불어 가는 쪽
        self.assertIn("#speed { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); grid-auto-rows: 28px; gap: 4px; }", SIM)  # 풍속 넷을 2×2 로(넷째가 잘리지 않게)
        self.assertNotIn("바람이 불어오는 쪽", SIM)
        self.assertIn('<div class="field fdir"><b>풍향', SIM)
        self.assertIn('<div class="field fspd"><b>풍속</b><div id="speed"></div></div>', SIM)

    def test_fixed_wind_is_the_default(self):
        """바람은 「직접 고르기」가 기본이다(2026-12-15 이찬영 요청). 처음 값은 기상청 지금 바람(실측)이고, 담당자가 고른 값은 덮지 않는다.
        직접 고른 바람(0~23시)은 지금 시각부터 본다."""
        self.assertIn('W = { mode: "fixed", dir: 315, speed: 1 }, wPicked = false', SIM)
        self.assertIn("if (!wPicked) { W.dir = d.timeline[0].dir; W.speed = d.timeline[0].speed; }", SIM)
        self.assertIn('if (W.mode === "fixed") sel = nowHour();', SIM)
        self.assertIn('function setMode(m) { if (W.mode !== m) { W.mode = m; sel = m === "fixed" ? nowHour() : 0; } }', SIM)
        self.assertIn('timeZone: "Asia/Seoul"', SIM)
        self.assertNotIn("처음 값은 지금 바람", SIM)  # 직접 고른 바람의 설명 글은 뺐다(2026-12-16 윤가언 요청)

    def test_forecast_wind_keeps_source(self):
        self.assertIn('? "출처: 기상청"', SIM)  # 예보 바람 글은 출처만 남긴다(2026-12-16 윤가언 요청)
        self.assertNotIn("기상청 바람: ${", SIM)


if __name__ == "__main__":
    unittest.main()

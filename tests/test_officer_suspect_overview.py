"""구청 화면 의심 구역 탭: 처음에는 대상 동 전체, 동을 고르면 지도 확대(2026-12-15 이찬영 요청, 아티팩트 '의심 구역 · 바뀐 후' 시안).

- 처음 열면 서구·북구 하단 대상 동 전체(22곳)를 지도에 보인다.
  위쪽 「대상 동」 칩은 「서구·북구 하단 전체」와 그 시각 냄새가 닿는(2단계 이상) 동이고, 동을 고르면 지도가 그 동으로 확대된다.
  지도에서 냄새가 닿는 동을 눌러도 그 동으로 확대된다. 지도 위 「전체 보기」는 다시 전체로 돌아간다.
  동 설명 칸이나 동 상세 화면의 「의심 구역에서 역추적 보기」로 오면 그 동이 바로 열린다.
- 전체일 때 후보·산단 몫은 냄새가 닿는 동마다의 예측 냄새 몫(backend/suspects.json)을 평균한 값이다. 새 점수를 만들지 않는다.
  동 하나를 고르면 의심 후보는 전처럼 그 동의 모델 몫 상위 3곳이다(test_officer_trace.py).
- 배치(2026-12-16 이찬영 요청): 왼쪽은 카드(의심 후보 목록 / 의심되는 산업단지 / 대기배출시설 종별 · 후보가 의심되던 시간 /
  등록 공장 생산품 · 과거 점검 이력), 오른쪽은 화면 높이를 다 쓰는 역추적 지도다.
- 의심 후보 목록은 예측 냄새 몫 5위까지 보인다(예전 「의심되는 사업장」 막대를 합쳤다). 4·5위는 의심 후보가 아니다(누를 수 없고 회색).
- 전체 지도는 냄새가 닿는 동과 후보에 맞춘다. 닿는 동이 없으면 대상 동 전체다.
  카드 이름과 역추적 지도 2D ↔ 3D 는 test_officer_suspect_map3d.py 가 본다.
- 예보(센서 동은 센서로 학습한 모델)로는 냄새가 닿지만 확산 계산으로는 그 시각 배출원 냄새가 닿지 않는 동은 후보·산단 몫이 없다.
  그 동을 고르면 빈 카드 대신 까닭과 배출원을 짚을 수 있는 동 단추를 한 카드로 보여 주고, 전체일 때는 평균에 0으로 든 동을 적는다(2026-12-15 이찬영 요청).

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
LEVELS = (ROOT / "prototype" / "levels.css").read_text(encoding="utf-8")
SUS_JS = ROOT / "backend" / "suspects.json"
NODE = shutil.which("node") or next((p for p in [os.path.expanduser("~/.local/node/bin/node")] if os.path.exists(p)), None)


def body(name: str) -> str:
    i = PAGE.index(f"function {name}(")
    return PAGE[i:PAGE.index("\nfunction ", i + 1)]


def run(js: str):
    """구청 화면의 의심 구역 계산(traceable ~ parksAll)을 지도 자료와 함께 node 로 돌린다. 단계는 확산 단계(diffLv)."""
    code = PAGE[PAGE.index("const REACH_LV"):PAGE.index("function suspectMap(")]
    req = "".join(f"require({json.dumps(str(ROOT / 'prototype' / 'data' / f))}); " for f in ["data.js", "emitters.js", "parks.js"])
    sus = f"\nsetSus(require({json.dumps(str(SUS_JS))}));\n"
    key_of = re.search(r"const keyOf = .*;", PAGE).group(0)
    diff_lv = re.search(r"const diffLv = .*;", PAGE).group(0)
    pre = f"global.window = {{}}; {req}const D = window.SUMGIL_DATA; {key_of}\n{diff_lv}\nconst lvOf = diffLv;\n"
    return json.loads(subprocess.run([NODE, "-e", pre + code + sus + js], capture_output=True, text=True, check=True).stdout)


class DefaultAllTest(unittest.TestCase):
    def test_opens_with_all_target_zones(self):
        self.assertIn("cand: 0, park: null, sAll: true,", PAGE)  # 처음에는 대상 동 전체
        self.assertIn('if (D.zones.some(q => q.id === z)) { S.zone = z; S.sAll = false; }', PAGE)  # 동 상세 화면에서 ?zone= 으로 오면 그 동
        self.assertIn("if (d.trace != null) { S.sAll = false; SV = null; } }", PAGE)  # 동 설명 칸의 「의심 구역에서 역추적 보기」도 그 동

    def test_chips_are_all_then_reached_zones(self):
        b = body("zoneChips")
        self.assertIn('<button type="button" data-sall aria-pressed="${S.sAll}">서구·북구 하단 전체</button>', b)
        self.assertIn("const list = S.sAll || zs.some(q => q.id === S.zone) ? zs : [D.zones.find(q => q.id === S.zone), ...zs];", b)  # 고른 동이 1단계여도 칩에 보인다
        self.assertIn("const b = base(), cur = b.cols[b.i], t = cur.t, zs = traceZones(t), all = S.sAll,", body("renderSuspect"))

    def test_map_back_to_all(self):
        self.assertIn('${all ? "" : `<button type="button" class="go" data-sall>← 전체 보기</button>`}', body("renderSuspect"))
        self.assertIn("else if (d.sall != null) { S.sAll = true; S.cand = 0; S.syncPark = true; SV = null; }", PAGE)


class ZoomTest(unittest.TestCase):
    def test_extent_is_reached_zones_or_the_chosen_zone(self):
        b = body("drawSusMap")
        self.assertIn("const fitZ = all ? (SM.zs.length ? SM.zs : D.zones) : [z];", b)  # 전체는 냄새가 닿는 동, 없으면 대상 동 전체
        self.assertIn("fitZ.flatMap(q => [q.poly, ...(q.more || [])])", b)
        self.assertIn("concat(cands, all ? [] : [centerOf(z)])", b)  # 후보와 동 가운데가 모두 들어오게

    def test_moves_view_when_zone_changes(self):
        b = body("drawSusMap")
        self.assertIn('if (SM_VB && SM_KEY !== key && !SV && !matchMedia("(prefers-reduced-motion: reduce)").matches) zoomSusMap(SM_NOW || SM_VB, vb);', b)
        self.assertIn("const w = a[2] * (b[2] / a[2]) ** e,", body("zoomSusMap"))  # 너비는 배율로 바꿔 확대처럼 보이게
        self.assertIn('addEventListener("resize", () => { if (S.view !== "suspect" || smRaf) return;', PAGE)  # 창 크기가 바뀌면 다시 맞춘다

    def test_map_drawn_after_layout(self):
        b = body("renderSuspect")
        self.assertLess(b.index('$("mainCard").innerHTML ='), b.index("drawSusMap();"))  # 지도 칸 크기를 재고 그린다


class LayoutTest(unittest.TestCase):
    def test_card_order_follows_mock(self):
        b = body("renderSuspect")
        # 2026-12-16 이찬영 요청: 의심되던 시간을 산업단지 위로, 등록 공장 생산품은 산업단지 칸 안으로
        order = ["candTable(cands, parks, ctx, top5)", "histCard(c, ctx)", "parkCard(parks, cands, ctx)", "inspectCard()", "moreNotes("]
        idx = [b.index(x) for x in order]
        self.assertEqual(idx, sorted(idx))

    def test_title_and_time_move_into_tab(self):
        self.assertIn('document.body.classList.toggle("sus", S.view === "suspect");', PAGE)
        self.assertIn("body.sus .titlerow { display: none; }", PAGE)
        self.assertIn('<div class="sushead"><h1>의심 구역</h1>', body("renderSuspect"))
        # 기준 시각은 바람 칩과 같은 칩이고, 지금이면 「기준 지금」만 쓴다(2026-12-16 이찬영 요청)
        self.assertIn('<div class="smbar"><b>역추적 지도</b>${TAG.pred}<span class="tag ${isObs ? "obs" : ""}">기준 ${b.live && cur.now ? "지금" : bare(cur.full)}</span><span class="tag ${isObs ? "obs" : ""}">', body("renderSuspect"))

    def test_candidates_are_not_confirmed_causes(self):
        self.assertIn('<span class="warn">원인을 확정한 것이 아니에요. 점검 참고 자료예요.</span>', body("candTable"))

    def test_top5_only_three_are_candidates(self):
        b = body("candTable")
        self.assertIn("more = top5.slice(cands.length)", b)
        self.assertIn('cands.map((x, i) => `<tr class="row ${i === S.cand ? "sel" : ""}" data-cand="${i}">', b)
        self.assertIn('more.map((x, j) => `<tr class="dim"><td>', b)  # 4·5위는 누를 수 없다(data-cand 가 없다)
        self.assertNotIn('<tr class="dim" data-cand', b)
        self.assertIn("4·5위는 몫이 작아 의심 후보에 넣지 않았어요.", body("candNote"))  # 설명은 탭 맨 아래 「자세히」 안
        self.assertNotIn("function top5Card", PAGE)  # 예전 「의심되는 사업장」 막대는 표에 합쳤다
        r = body("renderSuspect")
        self.assertIn("all ? suspectsAll(t, zs, 5) : suspects(t, z, 5)", r)
        self.assertIn("all ? suspectsAll(t, zs) : suspects(t, z)", r)  # 후보는 3곳

    def test_grade_card_removed(self):
        # 「대기배출시설 종별」 카드는 산업단지 칸의 대기배출시설 수(1~3종)와 「공개 자료 전체 보기」 창의 종별 표와 겹쳐 뺐다(2026-12-16 이찬영 요청)
        self.assertNotIn("function gradeCard", PAGE)
        self.assertNotIn("EMG_C", PAGE)
        self.assertIn('<table class="grades" aria-label="대기배출시설 종별 사업장 수">', body("parkFull"))  # 종별 표는 창에 남는다

    def test_public_data_window(self):
        self.assertIn('<dialog class="confirm pkdlg" id="pkDlg" aria-labelledby="pkH">', PAGE)
        self.assertIn('$("pkBody").innerHTML = parkFull(k, info); dlg.showModal();', PAGE)
        self.assertIn("출처: ${PK.meta.sources.map(", body("parkFull"))
        self.assertIn('sec("출처", PK ? `산업단지 공개 자료 ${PK.meta.sources.map(', body("moreNotes"))  # 카드 숫자의 출처는 탭 맨 아래 「자세히」에도 적는다


class NoShareTest(unittest.TestCase):
    def test_dong_without_share_gets_one_card(self):
        b = body("renderSuspect")
        self.assertIn("const ok = zs.filter(q => hasShare(t, q)), miss = zs.filter(q => !hasShare(t, q));", b)
        self.assertIn(": !traced ? noShare(all ? zs : [z], t, ok)", b)  # 전체에서 짚을 동이 하나도 없을 때도
        self.assertIn("const hasShare = (t, z) => !SUS || suspects(t, z).length > 0 || parksOf(t, z).length > 0;", PAGE)  # 몫 자료를 못 불러오면 「자료 없음」 안내를 그대로 둔다

    def test_card_says_why_and_offers_traceable_dongs(self):
        b = body("noShare")
        self.assertIn("서구청 악취 센서 자료로 학습한 모델이 ${lvOf(t, z.id)}단계로 예측했어요.", b)
        self.assertIn("하지만 의심 후보를 고르는 확산 계산(바람 따라 냄새가 퍼지는 계산)으로는 이 시각 배출원 냄새가", b)
        self.assertIn("센서 자리는 냄새가 잡히는 곳이지 나는 곳이 아니라서, 센서만으로는 배출원을 고르지 않아요.", b)
        self.assertIn('배출원을 짚을 수 있는 동 ${ok.length}곳: ${ok.map(q => `<button type="button" class="go" data-z="${q.id}">', b)
        self.assertIn("센서 자료 출처: 대구광역시 서구청 대기정보시스템", b)  # 센서 자료를 쓴 결과에는 출처를 적는다

    def test_all_mode_note_names_zero_dongs(self):
        self.assertIn('${ctx.miss.length ? ` ${ctx.miss.map(q => q.name).join("·")}은 예보로는 냄새가 닿지만 확산 계산으로는 배출원 냄새가 닿지 않아 0으로 평균했어요', body("candNote"))


@unittest.skipUnless(NODE, "node 가 없어 계산 확인을 건너뛴다")
class AllZonesCalcTest(unittest.TestCase):
    """예보 조건 48개 모두: 전체일 때 몫은 냄새가 닿는 동마다의 모델 몫 평균이다."""

    @classmethod
    def setUpClass(cls):
        t = SUS_JS.read_text(encoding="utf-8")
        cls.S = json.loads(t[t.index("{"):t.rindex("}") + 1])
        cls.rows = run("""
const out = [];
for (const k of Object.keys(SUS.share)) {
  const m = k.match(/^d(\\d+)_s([\\d.]+)_(\\w+?)_b1_t1$/), t = { dir: +m[1], speed: +m[2], period: m[3] }, zs = traceZones(t);
  out.push({ k, zs: zs.map(z => z.id), ok: zs.map(z => hasShare(t, z)), top: zs.map(z => suspects(t, z).map(c => c.id)),
    got: suspectsAll(t, zs, 5).map(c => [c.id, c.share, c.hit.map(z => z.id)]),
    parks: parksAll(t, zs).map(p => [p.name, p.share, p.hit.length]),
    each: zs.map(z => Object.fromEntries(parksOf(t, z).map(p => [p.name, p.share]))) });
}
console.log(JSON.stringify(out));""")

    def test_candidate_share_is_mean_of_model_shares(self):
        area = set(self.S["areaParks"])
        n = 0
        for r in self.rows:
            if not r["zs"]:
                self.assertEqual(r["got"], [])  # 냄새가 닿는 동이 없으면 후보도 없다
                continue
            mean = {}
            for zid in r["zs"]:
                for i, v in self.S["share"][r["k"]].get(zid, []):
                    cid = self.S["cands"][i]
                    if cid not in area:
                        mean[cid] = mean.get(cid, 0) + v / len(r["zs"])
            want = sorted((v for v in mean.values() if v > 0), reverse=True)[:5]
            with self.subTest(k=r["k"]):
                self.assertEqual([round(v, 6) for _, v, _ in r["got"]], [round(v, 6) for v in want])  # 평균 몫이 큰 순서
                for cid, v, _ in r["got"]:
                    self.assertAlmostEqual(mean[cid], v, places=6)
            n += 1
        self.assertGreater(n, 0)

    def test_hit_zones_are_where_candidate_is_top_three(self):
        for r in self.rows:
            for cid, _, hit in r["got"]:
                with self.subTest(k=r["k"], c=cid):
                    self.assertEqual(hit, [zid for zid, top in zip(r["zs"], r["top"]) if cid in top])

    def test_diffusion_reached_dongs_always_traceable(self):
        """확산 단계로 냄새가 닿는(2단계 이상) 동은 언제나 몫이 있다. 안내 카드는 서버 예보(센서 학습 모델)가 단계를 올린 때만 뜬다."""
        for r in self.rows:
            with self.subTest(k=r["k"]):
                self.assertTrue(all(r["ok"]))

    def test_park_share_is_mean_of_zone_park_shares(self):
        for r in self.rows:
            with self.subTest(k=r["k"]):
                shares = [v for _, v, _ in r["parks"]]
                self.assertEqual(shares, sorted(shares, reverse=True))
                for name, v, hit in r["parks"]:
                    vals = [e.get(name, 0) for e in r["each"]]
                    self.assertAlmostEqual(v, sum(vals) / len(vals), places=6)
                    self.assertEqual(hit, sum(1 for x in vals if x > 0))  # 몫이 있는 동 수


if __name__ == "__main__":
    unittest.main()

"""구청 화면 역추적: 냄새가 닿는 동이면 하고, 의심 후보는 예측 모델이 고른 순서 그대로 보인다(2026-12-15 이찬영 결정).

- 역추적(의심 구역 탭, 실시간 악취 현황의 「의심 구역에서 역추적 보기」, 현황 리포트의 의심 구역 절)은 그 시각 냄새가 닿는 동에서 한다.
  냄새가 닿는 동은 지도가 색을 칠하는 2단계 이상인 동이다(단계는 지도·이름표와 같은 lvOf).
  처음에는 악취 센서가 있는 동 5곳만 했으나, 후보를 확산 모델 몫으로 고르게 되면서 센서와 상관없이 넓혔다.
- 의심 후보 순서는 예측 모델과 같아야 한다.
  후보마다 그 동 냄새에 보탠 몫(확산 모델에서 입자 꼬리표를 후보로 바꿔 계산, scripts/export_suspects.py → backend/suspects.json)이 큰 3곳이다.
  예측 계산에서 그 동 냄새에 닿지 않는(몫 0) 배출원은 후보에 넣지 않는다.
- 바람 위쪽 부채꼴(각도·거리)로 후보를 거르지 않는다.
  부채꼴로 거르면 모델이 보기에 냄새를 가장 많이 보낸 배출원이 빠지는 때가 있었다(센서 동 3단계 이상 34건 중 12건).
- 「의심되는 산업단지」 칸은 예측 계산에서 그 동 냄새에 몫이 있는 산단만, 몫이 큰 순서로 보인다(제3산단은 산단 전체 몫, suspects.json areaParks).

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
SUS_JS = ROOT / "backend" / "suspects.json"
NODE = shutil.which("node") or next((p for p in [os.path.expanduser("~/.local/node/bin/node")] if os.path.exists(p)), None)
EACH = """
const out = [];
for (const k of Object.keys(SUS.share)) {
  const m = k.match(/^d(\\d+)_s([\\d.]+)_(\\w+?)_b1_t1$/), t = { dir: +m[1], speed: +m[2], period: m[3] };
  for (const z of traceZones(t)) out.push(row(k, t, z));
}
console.log(JSON.stringify(out));"""


def body(name: str) -> str:
    i = PAGE.index(f"function {name}(")
    return PAGE[i:PAGE.index("\nfunction ", i + 1)]


def load_js(p: Path) -> dict:
    t = p.read_text(encoding="utf-8")
    return json.loads(t[t.index("{"):t.rindex("}") + 1])


def run(js: str, suspects=True):
    """구청 화면의 의심 구역 계산(traceable ~ parksOf)을 data.js·emitters.js·parks.js·backend/suspects.json 과 함께 node 로 돌린다.
    단계는 확산 단계(diffLv)를 쓴다. suspects=False 면 후보 몫 자료를 못 받은 때."""
    code = PAGE[PAGE.index("const REACH_LV"):PAGE.index("function suspectMap(")]
    files = ["data.js", "emitters.js", "parks.js"]
    req = "".join(f"require({json.dumps(str(ROOT / 'prototype' / 'data' / f))}); " for f in files)
    sus = f"\nsetSus({f'require({json.dumps(str(SUS_JS))})' if suspects else 'null'});\n"
    key_of = re.search(r"const keyOf = .*;", PAGE).group(0)
    diff_lv = re.search(r"const diffLv = .*;", PAGE).group(0)
    pre = f"global.window = {{}}; {req}const D = window.SUMGIL_DATA; {key_of}\n{diff_lv}\nconst lvOf = diffLv;\n"
    return json.loads(subprocess.run([NODE, "-e", pre + code + sus + js], capture_output=True, text=True, check=True).stdout)


class NoWedgeTest(unittest.TestCase):
    def test_no_wedge_filter_or_drawing(self):
        for word in ("WEDGE", "wedgeOf", "halfOf", "parksUpwind", "rgba(214,66,63,.12)"):
            self.assertNotIn(word, PAGE)
        b = body("suspects")
        self.assertNotIn("t.dir", b)  # 바람 방향으로 거르지 않는다
        self.assertIn(".filter(c => c.share > 0)", b)

    def test_distance_is_measured_from_dong_center(self):
        self.assertIn("const placeOf = (z, q) => { const p = centerOf(z),", PAGE)
        self.assertIn("const centerOf = z => ({ x: z.labelAt[0], y: z.labelAt[1] });", PAGE)


class ReachZonesTest(unittest.TestCase):
    def test_trace_where_map_paints(self):
        self.assertIn("const REACH_LV = 2;", PAGE)  # 지도는 1단계(못 느끼는 농도)를 칠하지 않는다
        self.assertIn("const traceable = (zid, t = traceT()) => lvOf(t, zid) >= REACH_LV;", PAGE)
        for word in ("FC_FAIL", "센서 자료 없음", "악취 센서 있는 동", "센서가 있는 동에서만"):
            self.assertNotIn(word, PAGE)  # 센서 동만 하던 때의 안내가 남지 않는다

    def test_suspect_tab(self):
        b = body("renderSuspect")
        self.assertIn("const reach = all ? zs.length > 0 : traceable(z.id, t), traced =", b)  # 동 하나면 그 동이 냄새가 닿을 때만, 전체면 닿는 동이 있을 때만
        self.assertIn("noTrace(z, t, zs)", b)
        self.assertIn("${zoneChips(t, zs)}", b)  # 대상 동: 전체 + 그 시각 냄새가 닿는 동
        self.assertIn('aria-label="${q.name} ${l}단계"><i style="background:var(--l${l})"', PAGE)  # 단계를 함께 적는다

    def test_map_click_only_where_odor_reaches(self):
        self.assertIn('${lq >= REACH_LV ? `data-z="${q.id}" style="cursor:pointer"` : ""}', body("suspectMap"))

    def test_faint_zone_offers_reached_zones(self):
        b = body("noTrace")
        self.assertIn("역추적은 냄새가 닿는 동(2단계 이상)에서 해요.", b)
        self.assertIn('class="go" data-z="${q.id}"', b)  # 냄새가 닿는 동을 눌러 고른다
        self.assertIn("이 시각에는 냄새가 닿는 동(2단계 이상)이 없어요.", b)

    def test_live_link_only_where_odor_reaches(self):
        b = body("renderZone")
        self.assertIn('(S.view === "live" ? (traceable(z.id) ? `<button type="button" class="go" data-view="suspect" data-trace>', b)
        self.assertIn("냄새가 거의 닿지 않아(1단계) 역추적하지 않아요.", b)

    def test_report_traces_from_thickest_zone(self):
        b = body("curData")
        self.assertIn("focus = s.rows.find(r => r.l >= WATCH) || null;", b)
        self.assertIn("cands: focus ? suspects(s.cur.t, focus.z) : [],", b)


@unittest.skipUnless(NODE, "node 가 없어 계산 확인을 건너뛴다")
class CalcTest(unittest.TestCase):
    def test_trace_zones_follow_levels(self):
        rows = run("""
const out = [];
for (const k of Object.keys(SUS.share)) { const m = k.match(/^d(\\d+)_s([\\d.]+)_(\\w+?)_b1_t1$/), t = { dir: +m[1], speed: +m[2], period: m[3] };
  out.push({ k, got: traceZones(t).map(q => [q.id, lvOf(t, q.id)]), want: D.zones.filter(q => lvOf(t, q.id) >= 2).map(q => q.id).sort() }); }
console.log(JSON.stringify(out));""")
        self.assertEqual(len(rows), 64)
        for r in rows:
            with self.subTest(k=r["k"]):
                self.assertEqual(sorted(i for i, _ in r["got"]), r["want"])  # 2단계 이상인 동은 모두, 1단계인 동은 빼고
                lv = [v for _, v in r["got"]]
                self.assertEqual(lv, sorted(lv, reverse=True))  # 짙은 동부터
        self.assertGreater(sum(len(r["got"]) for r in rows), 5 * 64 // 2)  # 센서 동 5곳보다 넓다

    def test_every_reached_zone_has_a_source(self):
        """냄새가 닿는 동(2단계 이상)이면 의심 후보나 의심되는 산업단지가 꼭 있다."""
        rows = run("const row = (k, t, z) => ({ k, z: z.name, n: suspects(t, z).length + parksOf(t, z).length });" + EACH)
        self.assertTrue(rows)
        for r in rows:
            with self.subTest(k=r["k"], z=r["z"]):
                self.assertGreater(r["n"], 0)

    def test_candidates_are_the_models_top_three(self):
        """센서 동 × 예보 조건 64개 모두: 후보는 모델 몫이 가장 큰 후보 점 3곳이고, 몫이 큰 순서다(방향·거리로 거르지 않는다)."""
        rows = run("""
const area = new Set(Object.keys(SUS.areaParks));
const row = (k, t, z) => ({ k, z: z.name, got: suspects(t, z).map(c => [c.id, c.share]),
  all: (SUS.share[k][z.id] || []).map(([i, v]) => [SUS.cands[i], v]).filter(([id]) => !area.has(id)) });""" + EACH)
        for r in rows:
            with self.subTest(k=r["k"], z=r["z"]):
                model = dict(r["all"])
                self.assertEqual([v for _, v in r["got"]], sorted(model.values(), reverse=True)[:3])  # 모델 몫 상위 3곳, 큰 순서
                for i, v in r["got"]:
                    self.assertEqual(model[i], v)  # 화면 몫 = 그 후보의 모델 몫
                self.assertTrue(all(v > 0 for _, v in r["got"]))  # 냄새에 닿지 않는 배출원은 후보가 아니다
        self.assertTrue(any(r["got"] for r in rows))

    def test_parks_follow_model_share(self):
        rows = run("""
const row = (k, t, z) => ({ k, z: z.name, parks: parksOf(t, z).map(p => [p.name, p.share]),
  third: areaShare(t, z.id, "제3산단") });""" + EACH)
        for r in rows:
            with self.subTest(k=r["k"], z=r["z"]):
                shares = [v for _, v in r["parks"]]
                self.assertEqual(shares, sorted(shares, reverse=True))  # 몫이 큰 순서
                self.assertTrue(all(v > 0 for v in shares))  # 냄새를 보내지 않은 산단은 보이지 않는다
                self.assertLessEqual(sum(shares), 100.1)
                if r["third"] > 0:  # 산단 전체에 고르게 둔 제3산단도 몫이 있으면 산단 칸에 나온다
                    self.assertIn(["제3산단", r["third"]], r["parks"])
        self.assertTrue(any(r["third"] > 0 for r in rows))

    def test_group_park_follows_its_factories(self):
        """공장 묶음의 산단은 묶음 안 공장이 가장 많이 든 산단이다. 염색산단 등록 공장 묶음은 모두 염색산단이다."""
        rows = run("console.log(JSON.stringify(CANDS.filter(c => c.group === 'dye' || c.group === 'industry').map(c => [c.id, c.park, c.pts.filter(([x, y]) => parkAt(x, y) === c.park).length, c.n])))")
        self.assertTrue(rows)
        for cid, park, inside, n in rows:
            with self.subTest(c=cid):
                self.assertGreaterEqual(inside * 2, n)  # 절반 넘게 그 산단 안
                if cid.startswith("dye:"):
                    self.assertEqual(park, "염색산단")

    def test_no_suspects_file_means_no_candidates(self):
        n = run("console.log(JSON.stringify(D.zones.map(z => suspects({ dir: 270, speed: 1, period: 'night' }, z).length)))", suspects=False)
        self.assertEqual(set(n), {0})  # 몫 자료가 없으면 순서를 지어내지 않는다

    def test_every_candidate_has_model_share(self):
        ids = run("console.log(JSON.stringify(CANDS.map(c => c.id)))")
        s = load_js(SUS_JS)
        self.assertEqual(sorted(ids), sorted(i for i in s["cands"] if i not in s["areaParks"]))


class ModelShareTest(unittest.TestCase):
    """suspects.json 이 지금 data.js(예측 모델 결과)와 맞는지. 어긋나면 scripts/export_suspects.py 를 다시 돌린다."""

    @classmethod
    def setUpClass(cls):
        cls.S = load_js(SUS_JS)
        cls.D = load_js(ROOT / "prototype" / "data" / "data.js")

    def test_made_from_current_data_js(self):
        self.assertEqual(self.S["meta"]["dataGenerated"], self.D["meta"]["generated"])

    def test_shares_add_up_to_zone_sources(self):
        """후보와 산단 전체 배출원의 몫을 종류별로 더하면 data.js 의 종류별 몫(정수 %)과 같다."""
        groups = [g["id"] for g in self.D["meta"]["groups"]]
        group_of = lambda cid: "industry" if cid in self.S["areaParks"] else cid.split(":")[0]  # noqa: E731
        n = 0
        for k, zs in self.D["zoneSources"].items():
            if not k.endswith("_b1_t1"):
                continue
            for zid, want in zs.items():
                got = dict.fromkeys(groups, 0.0)
                for i, v in self.S["share"][k].get(zid, []):
                    got[group_of(self.S["cands"][i])] += v
                for g, w in zip(groups, want):
                    with self.subTest(k=k, z=zid, g=g):
                        self.assertAlmostEqual(got[g], w, delta=0.6)  # 정수 반올림 ±0.5
                n += 1
        self.assertGreater(n, 0)

    def test_area_parks_are_map_parks(self):
        names = {p["name"] for p in self.D["parks"] if p.get("src")}
        self.assertTrue(self.S["areaParks"])
        self.assertTrue(set(self.S["areaParks"].values()) <= names)

    def test_no_business_names(self):
        ok = re.compile(r"(dye|industry|water|landfill|food):-?\d+,-?\d+")
        self.assertTrue(all(ok.fullmatch(c) or c in self.S["areaParks"] for c in self.S["cands"]))

    def test_page_ranks_only_by_model_share(self):
        b = body("suspects")
        self.assertIn(".sort((a, b) => b.share - a.share)", b)
        self.assertNotIn("weight", b)  # 종류 무게로 만든 점수를 쓰지 않는다
        self.assertIn('officerApi("/api/officer/suspects").then(j => { setSus(j); render(); });', PAGE)

    def test_only_officers_get_shares(self):
        """의심 후보 몫은 로그인한 담당자에게만 준다. 누구나 여는 화면 폴더에는 두지 않는다."""
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from backend import officers, server
        c = TestClient(server.app)
        self.assertEqual(c.get("/data/suspects.js").status_code, 404)
        self.assertEqual(c.get("/api/officer/suspects").status_code, 401)
        with patch.object(officers, "current_officer_id", return_value="o"):
            self.assertEqual(c.get("/api/officer/suspects").json(), self.S)


if __name__ == "__main__":
    unittest.main()

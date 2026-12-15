"""구청 화면 '의심 구역'의 후보마다 동 냄새에 보탠 몫(%)을 확산 모델로 계산한다.

실행: .venv/bin/python -X utf8 scripts/export_suspects.py      (약 4분 걸린다)
결과: prototype/data/suspects.js  (window.SUMGIL_SUSPECTS), prototype/data/stems.js (window.SUMGIL_STEMS, 첫 화면 지도 줄기의 시작점)

왜 만드나
- 의심 후보 순서는 예측 모델과 같아야 한다(2026-12-15 이찬영 결정).
  후보는 염색산단 등록 공장과 서대구산단 사업장을 500m 칸으로 묶은 것, 처리 시설·매립장 하나하나다(prototype/screens/public.html CANDS).
  확산 모델(odor_model_v1.py)은 종류별 몫(data.js zoneSources)만 저장해서, 같은 종류 안의 후보끼리는 견줄 수 없다.

어떻게 만드나
- build_sim_fields.py 와 같은 방법이다. odor_model_v1.py 를 그대로 불러 main() 과 같은 64개 조건을 같은 난수(조건마다 정해져 있다)로 다시 계산한다.
  입자 꼬리표를 '종류'에서 '후보'로 바꿔 후보별로 따로 쌓는다(난수와 입자 움직임은 같다).
- 후보별 합으로 낸 단계가 data.js 단계(frames, zoneLevels)와 같은지, 종류별로 더한 몫이 data.js zoneSources 와 같은지(정수 반올림 ±0.5%p) 확인한다.
- 몫(%) = 동 안 농도 합 가운데 그 후보 몫이다(zoneSources 와 같은 기준, 같은 동 경계 odor_model_v1.zone_mask).
- 제3산단은 산단 안에 고르게 둔 배출원이라 후보가 아니다. 몫은 따로 담아(areaParks) 화면의 「냄새가 온 산업단지」 칸에 쓴다.

data.js 를 다시 만들면 이것도 다시 만든다(sim.js 와 같다). 어긋나면 tests/test_officer_trace_sensor.py 가 알려 준다.
사업장 이름은 담지 않는다(후보 번호와 몫만).
"""
import json
import math
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import odor_model_v1 as M  # noqa: E402  불러오면 실제 지리(배출원·동 경계)를 읽는다
from build_sim_fields import levels, unrle  # noqa: E402

OUT = ROOT / "prototype" / "data" / "suspects.js"
STEMS = ROOT / "prototype" / "data" / "stems.js"  # 첫 화면 지도 줄기의 시작점(stems)
CELL = 500  # prototype/screens/public.html CELL 과 같다(공장 점을 500m 칸으로 묶어 후보 하나로 본다)
KST = timezone(timedelta(hours=9))


def load_js(p: Path) -> dict:
    t = p.read_text(encoding="utf-8")
    return json.loads(t[t.index("{"):t.rindex("}") + 1])


def cand_ids(D: dict, E: dict):
    """SOURCES 각 줄의 후보 번호와 후보 id 목록. id 는 화면(public.html CANDS 의 id)과 같은 방식으로 만든다."""
    seo = {(q["x"], q["y"]) for q in E["industry"]}  # emitters.js 는 소수 첫째 자리까지 적는다
    ids, idx = [], []
    for x, y, _, gi in M.SOURCES:
        g = M.GROUPS[gi]["id"]
        if g == "dye":
            tid = f"dye:{math.floor(x / CELL)},{math.floor(y / CELL)}"
        elif g == "industry":
            rx, ry = round(float(x), 1), round(float(y), 1)
            tid = f"industry:{math.floor(rx / CELL)},{math.floor(ry / CELL)}" if (rx, ry) in seo else "ind_3"
        else:  # 처리 시설·매립장: 가장 가까운 시설(시설마다 점 9개로 나눠 둔다)
            f = min((f for f in D["facilities"] if f["group"] == g), key=lambda f: (f["x"] - x) ** 2 + (f["y"] - y) ** 2)
            tid = f"{g}:{f['x']},{f['y']}"
        if tid not in ids:
            ids.append(tid)
        idx.append(ids.index(tid))
    return ids, np.array(idx)


def stems(D: dict, E: dict, S: dict, zones: set) -> dict:
    """첫 화면 지도 줄기의 시작점: 조건 → 센서 동 → 배출원 자리(points 번호)들, 그 동 냄새에 보탠 몫이 큰 순서(1% 이상).
    공장 묶음은 묶음 가운데에서 가장 가까운 실제 공장 자리를 쓴다. 몫과 종류는 담지 않는다(의심 후보는 구청 화면에만 보인다)."""
    pts = {}
    for g, rows in (("dye", D["sources"]), ("industry", [(q["x"], q["y"]) for q in E["industry"]])):
        for x, y in rows:
            pts.setdefault(f"{g}:{math.floor(x / CELL)},{math.floor(y / CELL)}", []).append([x, y])
    for f in D["facilities"]:
        pts[f"{f['group']}:{f['x']},{f['y']}"] = [[f["x"], f["y"]]]
    use = [i for i, c in enumerate(S["cands"]) if c not in S["areaParks"]]  # 산단 전체에 고르게 둔 배출원은 자리가 없다
    points = []
    for i in use:
        ps = pts[S["cands"][i]]
        cx, cy = (sum(p[k] for p in ps) / len(ps) for k in (0, 1))
        points.append(min(ps, key=lambda p: math.hypot(p[0] - cx, p[1] - cy)))
    rank = {k: {z: [use.index(i) for i, v in sorted(row, key=lambda r: -r[1]) if i in use and v >= 1] for z, row in sh.items() if z in zones}
            for k, sh in S["share"].items()}
    return {"points": points, "rank": rank}


def zone_masks(D: dict) -> dict:
    """data.js 동 경계(poly·holes·more)로 화면 격자 마스크를 만든다. 동 단계가 data.js zoneLevels 와 같은지 확인하는 데 쓴다."""
    import shapely
    ZX, ZY = np.meshgrid(*M.G.grid(M.OUT_RES))
    out = {}
    for z in D["zones"]:
        g = shapely.union_all([shapely.Polygon(z["poly"], z.get("holes") or None)] + [shapely.Polygon(m) for m in z.get("more") or []])
        out[z["id"]] = shapely.contains_xy(g, ZX, ZY)
    return out


def main():
    t0 = time.time()
    D = load_js(ROOT / "prototype" / "data" / "data.js")
    E = load_js(ROOT / "prototype" / "data" / "emitters.js")
    ids, tidx = cand_ids(D, E)
    print(f"후보 {len(ids) - 1}개 + 제3산단:", ids, flush=True)
    to_group = np.array([M.GI["industry" if i == "ind_3" else i.split(":")[0]] for i in ids])
    H, _ = M.build_city()
    Z = M.terrain()
    masks = zone_masks(D)
    ZX, ZY = np.meshgrid(*M.G.grid(M.OUT_RES))
    # 몫과 단계는 예측 모델과 같은 동 경계(odor_model_v1.zone_mask)로 센다. data.js 에 저장한 동 경계는 좌표를 반올림해 가장자리 칸이 다를 수 있다
    mz = {z["id"]: M.zone_mask(z, ZX, ZY) for z in M.ZONES if z["id"] in masks}
    groups0, sources0 = M.GROUPS, M.SOURCES
    tagged = [(x, y, w, int(k)) for (x, y, w, _), k in zip(sources0, tidx)]
    parts, parts_m, raw_g = {}, {}, {}  # 조건 → 동 → 후보별 농도 합(동 안 칸 합)
    M.GROUPS, M.SOURCES = [{"id": x} for x in ids], tagged
    for c5, c in M.simulate_many(H, Z, M.conditions()):
        k = M.key(*c5)
        parts[k] = {zid: c[:, m].sum(1) for zid, m in masks.items()}
        parts_m[k] = {zid: c[:, m].sum(1) for zid, m in mz.items()}
        raw_g[k] = np.stack([c[to_group == g].sum(0) for g in range(len(groups0))])
    M.GROUPS, M.SOURCES = groups0, sources0

    hmix, _ = M.mix_height(raw_g)
    ou_per = M.DYE_OER * 10.0 / (M.PER * M.RES * M.RES * hmix)
    NC = M.ONX * M.ONY
    bad = sum(int((levels(cg.sum(0) * ou_per).ravel() != unrle(D["frames"][k], NC)).sum()) for k, cg in raw_g.items())
    print(f"data.js 와 다른 칸: {bad} / {len(raw_g) * NC}", flush=True)
    if bad:
        raise SystemExit("다시 계산한 결과가 data.js 와 다르다. data.js 를 만든 뒤 입력 자료나 모델이 바뀌었는지 확인할 것.")

    def group_pct(part):
        return np.bincount(to_group, weights=part, minlength=len(groups0)) / max(float(part.sum()), 1e-30) * 100

    zbad, gap, gap_m, share = 0, [], [], {}
    for k, cg in raw_g.items():
        lv = levels(cg.sum(0) * ou_per).ravel()
        sk = {}
        for zid, m in masks.items():
            zbad += int(int(np.percentile(lv[mz.get(zid, m).ravel()], 95)) != D["zoneLevels"][k][zid])
            part = parts[k][zid]
            tot = float(part.sum())
            want = D["zoneSources"].get(k, {}).get(zid)
            if zid in parts_m[k]:
                part = parts_m[k][zid]
                tot = float(part.sum())
            if want:  # data.js 가 종류별 몫을 저장한 동(2단계 이상)
                gap.append((float(np.abs(group_pct(part) - want).max()), k, zid))
                gap_m.append(float(np.abs(group_pct(parts[k][zid]) - want).max()))
            if tot <= 0:
                continue
            row = [[i, round(float(v), 2)] for i, v in enumerate(part / tot * 100) if v >= 0.005]
            if row:
                sk[zid] = row
        share[k] = sk
    worst = max(gap)
    print(f"동 단계가 data.js 와 다른 곳: {zbad} / {len(raw_g) * len(masks)}", flush=True)
    print(f"종류별 몫과 data.js zoneSources(정수 %) 차이: 모델 동 경계 최대 {worst[0]:.2f}%p ({worst[1]} {worst[2]}) / {len(gap)}곳 · "
          f"(참고) data.js 동 경계로 세면 최대 {max(gap_m):.2f}%p", flush=True)
    if zbad or worst[0] > 0.6:  # zoneSources 는 정수 % 라 반올림(±0.5)만 다를 수 있다
        raise SystemExit("동 경계나 몫이 data.js 와 다르다")

    # 산단 전체에 고르게 둔 배출원(제3산단)은 그 점들이 든 산단 이름을 data.js 산단 경계에서 찾는다
    import shapely
    src = np.array([s_[:2] for s_ in sources0], float)
    area_parks = {}
    for i, cid in enumerate(ids):
        if cid != "ind_3":
            continue
        cx, cy = src[tidx == i].mean(0)
        name = next((pc["name"] for pc in D["parks"] if pc.get("src") and shapely.Polygon(pc["poly"]).contains(shapely.Point(cx, cy))), None)
        if not name:
            raise SystemExit("제3산단 배출원 점이 data.js 산단 경계 안에 없다")
        area_parks[cid] = name
    out = {
        "meta": {
            "generated": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
            "dataGenerated": D["meta"].get("generated"),
            "about": "의심 후보(염색산단 등록 공장·서대구산단 사업장 500m 칸 묶음, 처리 시설·매립장)마다 동 냄새에 보탠 몫(%). "
                     "확산 모델(예보와 같은 조건 b1_t1)에서 입자 꼬리표를 후보로 바꿔 계산했다. "
                     "areaParks 는 산단 전체에 고르게 둔 배출원(후보가 아니다)과 그 산단 이름이다.",
            "cell": CELL,
        },
        "cands": ids,  # share 의 [번호, 몫] 번호는 이 목록 순서다
        "areaParks": area_parks,
        "share": share,
    }
    OUT.write_text("// scripts/export_suspects.py 가 만든 파일이다. 직접 고치지 않는다. 사업장 이름 없이 후보 번호와 몫만 담는다.\n"
                   "window.SUMGIL_SUSPECTS = " + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    ref = json.loads((ROOT / "backend" / "sensor_ref.json").read_text(encoding="utf-8"))["nodes"]
    STEMS.write_text("// scripts/export_suspects.py 가 만든 파일이다. 직접 고치지 않는다.\nwindow.SUMGIL_STEMS = " +
                     json.dumps(stems(D, E, out, {v["zone_id"] for v in ref.values()}), separators=(",", ":")) + ";\n", encoding="utf-8")
    print(f"저장: {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1e3:.0f}KB, {time.time() - t0:.0f}초)")


if __name__ == "__main__":
    main()

"""구청 시뮬레이션 화면(prototype/screens/officer-sim.html)이 쓰는 배출원별 확산 결과를 만든다.

실행: .venv/bin/python scripts/build_sim_fields.py      (15~30분 걸린다)
결과: prototype/data/sim.js  (window.SUMGIL_SIM)

왜 따로 만드나
- 확산 모델(odor_model_v1.py)은 배출원 종류를 모두 더한 단계(data.js frames·zoneLevels)만 저장한다.
  구청 담당자가 배출량·조업 시간·배출원 자리를 바꿔 보려면 배출원마다 따로 계산한 농도가 있어야 한다.
- 농도는 배출 세기에 정비례한다(입자 하나의 무게 = 세기). 그래서 배출원별 농도에 바꾼 배율을 곱해 더하면
  모델을 다시 돌린 것과 같다. 화면은 이 더하기만 하고 확산을 새로 계산하지 않는다.

어떻게 만드나
- odor_model_v1.py 를 그대로 불러, main() 과 같은 순서·같은 난수로 192개 조건을 모두 다시 계산한다.
  입자에 붙는 꼬리표만 '종류'에서 '배출원 자리'로 바꿔 자리별로 따로 쌓는다(난수와 입자 움직임은 같다).
- 예보와 같은 조건(건물·지형 효과 켬, b1_t1) 48개만 저장한다. 저장 전에 자리별 합이 data.js 단계와 같은지 확인한다.
- 새 배출원(지도에서 고른 자리)용으로, 건물·지형 효과 없이(b0_t0) 처리 시설 하나 크기에서 내뿜은 모양(커널)을 48개 조건마다 만든다.
  평평한 땅이면 모양이 자리와 상관없이 같아서 화면이 옮겨 붙일 수 있다(가정: 건물·지형 효과 없음).

저장 방식: 농도(OU)를 log10 눈금 uint16 으로 바꿔(1/6000 자릿수 간격, 값 차이 0.04% 이내) 0이 아닌 칸만
          [건너뛸 칸 수, 이어진 칸 수, 값…] 으로 적고 base64. 다시 더한 단계가 data.js 와 모든 칸에서 같도록 맞춘다(quant_sites).
"""
import base64
import json
import math
import re
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import odor_model_v1 as M  # noqa: E402  불러오면 실제 지리(배출원·동 경계)를 읽는다

OUT = ROOT / "prototype" / "data" / "sim.js"
CUT = 1e-3               # OU. 이보다 옅은 칸은 0으로 둔다(배출원 9곳 합쳐도 0.01 OU 미만, 가장 낮은 기준 0.3 OU)
LMIN, SCALE = -3.0, 6000  # log10(OU) 눈금: 값 q(1~65535) → 10^((q-1)/SCALE + LMIN)
KERNEL_BACK = 3000.0      # 커널 배출점을 바람이 불어오는 쪽으로 3km 옮겨 바람 아래쪽을 7km까지 담는다
KERNEL_SPREAD = 120.0     # 새 배출원 크기(m): 처리 시설과 같게 반경 spread*0.6 안 점 9개로 나눈다(odor_model_v1.load_real_geo 와 같은 방식)


def sites():
    """배출원 자리 목록과 SOURCES 각 줄의 자리 번호. 이름(사업장명)은 넣지 않고 종류와 동 이름만 쓴다."""
    import shapely
    zone_of = lambda x, y: next((z["name"] for z in M.ZONES if shapely.contains_xy(M.ZONE_GEOMS.get(z["id"]) or shapely.Polygon(z["poly"]), x, y)), "")
    names = {}
    if (ROOT / "data" / "processed" / "odor_sources_extra.csv").exists():
        import pandas as pd
        ex = pd.read_csv(ROOT / "data" / "processed" / "odor_sources_extra.csv")
        for _, r in ex.iterrows():
            names[(r["group"], round(float(r["weight"]), 2))] = "폐수 처리 시설" if "폐수" in r["name"] else "하수 처리 시설" if "하수" in r["name"] else None
    seo = M.industry_points("서대구")
    seo = set() if seo is None else {(round(float(x), 1), round(float(y), 1)) for x, y in seo}
    out, idx = [], []
    src = np.array([s[:3] for s in M.SOURCES], float)
    for i, (x, y, w, gi) in enumerate(M.SOURCES):
        g = M.GROUPS[gi]["id"]
        if g == "dye":
            sid = "dye"
        elif g == "industry":
            sid = "ind_seodaegu" if (x, y) in seo else "ind_3"
        else:  # 처리 시설: 가장 가까운 시설 점(시설마다 점 9개로 나눠 둔다)
            f = min((fa for fa in M.FACILITIES if fa["group"] == g), key=lambda fa: (fa["x"] - x) ** 2 + (fa["y"] - y) ** 2)
            sid = f"{g}_{f['x']}_{f['y']}"
        if sid not in [s["id"] for s in out]:
            out.append({"id": sid, "group": g})
        idx.append([s["id"] for s in out].index(sid))
    idx = np.array(idx)
    for k, s in enumerate(out):
        m = idx == k
        s["weight"] = round(float(src[m, 2].sum()), 4)
        s["n"] = int(m.sum())
        cx, cy = (float(v) for v in np.average(src[m, :2], axis=0, weights=src[m, 2]))
        s["x"], s["y"] = round(cx), round(cy)
        g = s["group"]
        if g == "dye":
            s["label"], s["kind"] = f"염색산단 등록 공장 {s['n']}곳", "area"
        elif s["id"] == "ind_seodaegu":
            s["label"], s["kind"] = f"서대구산단 염색·가공 사업장 {s['n']}곳", "area"
        elif s["id"] == "ind_3":
            s["label"], s["kind"] = "제3산단(산단 안에 고르게 둔 가정)", "area"
        else:
            typ = names.get((g, round(s["weight"], 2))) or M.GROUPS[M.GI[g]]["label"]
            where = ("염색산단 안" if M.PARK is not None and M.PARK.contains(shapely.Point(cx, cy)) else zone_of(cx, cy) or
                     "서구 밖 " + "북동남서"[int(((math.degrees(math.atan2(cx, cy)) + 360 + 45) % 360) // 90)] + "쪽")
            s["label"], s["kind"] = f"{typ} · {where}", "point"
    # 같은 이름이 둘 이상이면 1, 2 를 붙인다
    for s in out:
        same = [o for o in out if o["label"] == s["label"]]
        if len(same) > 1:
            for i, o in enumerate(same, 1):
                o["label"] = o["label"].replace(" · ", f" {i} · ", 1)
    return out, idx


def quant(a: np.ndarray) -> np.ndarray:
    """OU 배열 → log10 눈금 값 q(0 = 없음, 1~65535)."""
    a = a.ravel()
    q = np.zeros(a.size, np.int64)
    on = a >= CUT
    q[on] = np.clip(np.round((np.log10(a[on]) - LMIN) * SCALE) + 1, 1, 65535)
    return q


def unquant(q: np.ndarray) -> np.ndarray:
    """q → OU. 화면(dec)처럼 float32 로 담았다가 float64 로 더한다."""
    return np.where(q > 0, 10.0 ** ((q - 1) / SCALE + LMIN), 0.0).astype(np.float32).astype(np.float64)


def quant_sites(ou: np.ndarray, want: np.ndarray) -> list:
    """배출원별 OU(자리 수, ONY, ONX) → 자리별 q. 눈금 때문에 합의 단계가 data.js 단계(want)와 달라지는 칸(기준값에 딱 걸린 칸)은
    그 칸에서 가장 큰 배출원의 q 를 한 눈금씩 옮겨 같게 맞춘다(값 차이 0.04% 이내)."""
    q = np.stack([quant(a) for a in ou])
    big = ou.reshape(len(ou), -1).argmax(0)
    for _ in range(20):
        got = levels(sum(unquant(x) for x in q))
        bad = np.flatnonzero(got != want)
        if not bad.size:
            return list(q)
        q[big[bad], bad] += np.where(got[bad] < want[bad], 1, -1)
    raise SystemExit("눈금을 옮겨도 단계가 맞지 않는 칸이 있다")


def enc(q: np.ndarray) -> str:
    """q(ONY*ONX) → [건너뛸 칸, 이어진 칸, 값…] uint16 → base64."""
    toks, p = [], 0
    nz = np.flatnonzero(q)
    i = 0
    while i < nz.size:
        j = i
        while j + 1 < nz.size and nz[j + 1] == nz[j] + 1:
            j += 1
        toks += [nz[i] - p, j - i + 1] + q[nz[i]:nz[j] + 1].tolist()
        p = nz[j] + 1
        i = j + 1
    return base64.b64encode(np.array(toks, "<u2").tobytes()).decode()


def dec(s: str, n: int) -> np.ndarray:
    u = np.frombuffer(base64.b64decode(s), "<u2")
    a = np.zeros(n, np.float64)
    i = p = 0
    while i < u.size:
        p += int(u[i]); c = int(u[i + 1]); i += 2
        a[p:p + c] = unquant(u[i:i + c].astype(np.int64))
        p += c; i += c
    return a


def levels(ou):
    lv = np.digitize(ou, M.OU_EDGES) + 1
    lv[ou < M.OU_FLOOR] = 0
    return lv.astype(np.uint8)


def unrle(s, n):
    a = np.zeros(n, np.uint8); p = 0
    for tok in s.split(","):
        c = int(tok[1:], 36); a[p:p + c] = ord(tok[0]) - 48; p += c
    return a


def main():
    t0 = time.time()
    site, sidx = sites()
    print("배출원 자리:", [(s["label"], s["weight"]) for s in site])
    H, _ = M.build_city()
    Z = M.terrain()
    # 입자 꼬리표만 자리 번호로: simulate() 는 GROUPS 길이만큼 따로 쌓고 SOURCES 넷째 칸을 꼬리표로 쓴다
    groups0, sources0 = M.GROUPS, M.SOURCES
    M.GROUPS = [{"id": s["id"]} for s in site]
    M.SOURCES = [(x, y, w, int(k)) for (x, y, w, _), k in zip(sources0, sidx)]
    to_group = np.array([M.GI[s["group"]] for s in site])
    per, raw_g = {}, {}
    combos = [(d, s, p, b, t) for d in M.DIRS for s in M.SPEEDS for p in M.PERIODS for b in (0, 1) for t in (0, 1)]
    for i, (d, s, p, b, t) in enumerate(combos):  # main() 과 같은 순서 = 같은 난수
        c = M.simulate(H, Z, d, s, p, b, t)
        if b and t:
            k = f"d{d}_s{s}_{p}"
            per[k] = c
            raw_g[M.key(d, s, p, b, t)] = np.stack([c[to_group == g].sum(0) for g in range(len(groups0))])
        if (i + 1) % 12 == 0:
            print(f"  {i + 1}/{len(combos)} 조건 ({time.time() - t0:.0f}초)", flush=True)
    M.GROUPS, M.SOURCES = groups0, sources0

    hmix, reach = M.mix_height(raw_g)
    ou_per = M.DYE_OER * 10.0 / (150 * M.RES * M.RES * hmix)
    print(f"공기층 높이 {hmix:.2f}m · 1 계산값 = {ou_per:.4g} OU")

    # data.js 와 같은지: 자리별 합 → 단계가 저장된 단계와 같아야 한다
    txt = (ROOT / "prototype" / "data" / "data.js").read_text(encoding="utf-8")
    D = json.loads(txt[txt.index("{"):txt.rindex("}") + 1])
    NC = M.ONX * M.ONY  # 화면 격자 칸 수
    bad = 0
    for k, cg in raw_g.items():
        bad += int((levels(cg.sum(0) * ou_per).ravel() != unrle(D["frames"][k], NC)).sum())
    print(f"data.js 와 다른 칸: {bad} / {len(raw_g) * NC}")
    if bad:
        raise SystemExit("다시 계산한 결과가 data.js 와 다르다. data.js 를 만든 뒤 입력 자료나 모델이 바뀌었는지 확인할 것.")

    # 동 칸 번호(255 = 동 밖)
    ZX, ZY = np.meshgrid(*M.G.grid(M.OUT_RES))
    zgrid = np.full(NC, 255, np.uint8)
    for i, z in enumerate(M.ZONES):
        m = M.zone_mask(z, ZX, ZY).ravel()
        assert not (m & (zgrid != 255)).any(), "동 경계가 겹친다"
        zgrid[m] = i

    # 저장할 값으로 되돌렸을 때도 동 단계가 data.js 와 같은지
    fields = {k: [enc(q) for q in quant_sites(c * ou_per, unrle(D["frames"][k + "_b1_t1"], NC))] for k, c in per.items()}
    zbad = cbad = 0
    for k, encs in fields.items():
        lv = levels(sum(dec(e, NC) for e in encs))
        cbad += int((lv != unrle(D["frames"][k + "_b1_t1"], NC)).sum())
        for i, z in enumerate(M.ZONES):
            zbad += int(int(np.percentile(lv[zgrid == i], 95)) != D["zoneLevels"][k + "_b1_t1"][z["id"]])
    print(f"저장 값으로 다시 낸 단계가 data.js 와 다른 곳: 칸 {cbad} / {len(fields) * NC}, 동 {zbad} / {len(fields) * len(M.ZONES)}")
    if zbad or cbad:
        raise SystemExit("저장 눈금이 거칠다")

    # 새 배출원용 커널: 건물·지형 효과 없이 세기 1(염색산단 전체와 같은 세기)을 처리 시설 하나 크기에서
    M.GROUPS = [{"id": "kernel"}]
    kernels, ksrc = {}, {}
    for d in M.DIRS:
        to = math.radians(d + 180)
        kx, ky = round(-KERNEL_BACK * math.sin(to) / M.OUT_RES) * M.OUT_RES, round(-KERNEL_BACK * math.cos(to) / M.OUT_RES) * M.OUT_RES
        ring = [(0.0, 0.0)] + [(math.cos(a) * KERNEL_SPREAD * 0.6, math.sin(a) * KERNEL_SPREAD * 0.6) for a in np.linspace(0, 2 * math.pi, 8, endpoint=False)]
        M.SOURCES = [(kx + dx, ky + dy, 1.0 / len(ring), 0) for dx, dy in ring]
        for s in M.SPEEDS:
            for p in M.PERIODS:
                k = f"d{d}_s{s}_{p}"
                kernels[k] = enc(quant(M.simulate(H, Z, d, s, p, 0, 0)[0] * ou_per))
                ksrc[k] = [kx, ky]
    M.GROUPS, M.SOURCES = groups0, sources0
    print(f"커널 {len(kernels)}개 ({time.time() - t0:.0f}초)")

    # 새 배출원 근사가 얼마나 맞나: 처리 시설을 '같은 자리에' 커널로 다시 놓았을 때 동 단계가 원래와 같은 비율.
    # 화면(officer-sim.html eachAdd)과 같은 방법으로 옮겨 붙인다. 건물 사이 16곳 평균 모양도 견줘 봤지만(2026-12-12) 더 낫지 않아 평평한 모양을 쓴다.
    zone_lv = lambda ou: [int(np.percentile(levels(ou)[zgrid == i], 95)) for i in range(len(M.ZONES))]
    same = total = off2 = 0
    for k, encs in fields.items():
        ous = [dec(e, NC) for e in encs]
        base = zone_lv(sum(ous))
        K = dec(kernels[k], NC).reshape(M.ONY, M.ONX)
        for j, st in enumerate(site):
            if st["kind"] != "point":
                continue
            dc, dr = math.floor((st["x"] - ksrc[k][0]) / M.OUT_RES + 0.5), math.floor((st["y"] - ksrc[k][1]) / M.OUT_RES + 0.5)
            add = np.zeros((M.ONY, M.ONX))
            r0, r1, c0, c1 = max(0, dr), min(M.ONY, M.ONY + dr), max(0, dc), min(M.ONX, M.ONX + dc)
            add[r0:r1, c0:c1] = st["weight"] * K[r0 - dr:r1 - dr, c0 - dc:c1 - dc]
            got = zone_lv(sum(o for i, o in enumerate(ous) if i != j) + add.ravel())
            same += sum(g == b for g, b in zip(got, base)); off2 += sum(abs(g - b) > 1 for g, b in zip(got, base)); total += len(base)
    print(f"처리 시설을 같은 자리에 커널로 다시 놓았을 때 동 단계가 같은 곳: {same} / {total} ({same / total:.1%}), 2단계 넘게 다른 곳 {off2}")

    rle = []
    p = 0
    while p < zgrid.size:
        q = p
        while q < zgrid.size and zgrid[q] == zgrid[p]:
            q += 1
        rle.append(f"{zgrid[p]}:{q - p}")
        p = q
    out = {
        "meta": {
            "generated": time.strftime("%Y-%m-%d %H:%M"), "from": "scripts/build_sim_fields.py",
            "dataGenerated": D["meta"]["generated"], "x0": M.X0, "y0": M.Y0, "nx": M.ONX, "ny": M.ONY, "res": M.OUT_RES,
            "cut": CUT, "lmin": LMIN, "scale": SCALE, "ouFloor": M.OU_FLOOR, "ouEdges": M.OU_EDGES,
            "dyeOerKm3": round(M.DYE_OER * 60 / 1e3),  # 세기 1 = 염색산단 악취배출총량(천 OU·m³/분, 실측)
            "condition": "건물·지형 효과 켬(b1_t1), 밤 배출 낮과 같음 — 예보·3D 지도와 같은 조건",
            "kernel": f"새 배출원: 건물·지형 효과 없이(b0_t0) 세기 1을 처리 시설 하나 크기(반경 {KERNEL_SPREAD * 0.6:.0f}m 안 점 9개)에서 내뿜은 모양(가정)",
            "kernelRadius": KERNEL_SPREAD * 0.6,
            # 처리 시설을 같은 자리에 커널로 다시 놓았을 때: 견준 동 수(시설 × 바람 조건 × 동), 단계가 같은 수, 2단계 넘게 다른 수
            "kernelCheck": {"total": total, "same": same, "off2": off2, "sites": sum(1 for st in site if st["kind"] == "point"), "conds": len(fields)},
        },
        "zones": [z["id"] for z in M.ZONES],
        "zoneGrid": ",".join(rle),
        "sites": site,
        "fields": fields,
        "kernels": kernels, "kernelSrc": ksrc,
    }
    OUT.write_text("// scripts/build_sim_fields.py 가 만든 파일 — 직접 고치지 않는다\nwindow.SUMGIL_SIM = " +
                   json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    print(f"저장: {OUT} ({OUT.stat().st_size / 1e6:.1f}MB, {time.time() - t0:.0f}초)")


if __name__ == "__main__":
    main()

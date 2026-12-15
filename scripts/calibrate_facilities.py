"""처리 시설(하수·폐수·매립장·음식물) 배출 세기를 부지경계선 복합악취 실측값에 맞춘다.

전에는 다섯 곳 세기 합계를 0.75(가정)로 두고 실측 비율로 나눴다. 이제는 시설마다 확산 계산(건물·지형 효과 켬, 낮)에서
부지경계선(시설 중심에서 spread_m 둘레)의 바람 아래쪽 가장 진한 값이, 조건들의 가운데 값으로 실측 boundary_ou 와 같아지게 세기를 정한다.
실측: 이찬형 외 2016(하수·폐수·음식물), 사후환경영향조사 2016~2019(매립장). 낮만 쓰는 것은 현장 측정이 낮에 하기 때문이다.
경계 값에는 그 시설 자기 몫만 넣는다(이웃 시설과 염색산단 공장 몫은 빼고 본다. 실측이 그 시설을 잰 값이라서).

    .venv/Scripts/python -X utf8 scripts/calibrate_facilities.py      (약 6분, data/processed/odor_sources_extra.csv 의 weight 를 고친다)
그 뒤 odor_model_v1.py → build_sim_fields.py → export_suspects.py 를 다시 돌린다.
"""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import odor_model_v1 as M  # noqa: E402

CSV = ROOT / "data" / "processed" / "odor_sources_extra.csv"


def main():
    t0 = time.time()
    ex = pd.read_csv(CSV)
    loc = [tuple(float(v) for v in M.G.to_local(r["lon"], r["lat"])) for _, r in ex.iterrows()]
    use = [i for i, (x, y) in enumerate(loc) if M.G.inside(x, y, pad=-50)]  # odor_model_v1 와 같은 걸러내기
    H, _ = M.build_city()
    Z = M.terrain()
    # 꼬리표: 0 = 염색산단(공기층 높이용), 1 = 다른 산단, 2 + k = 시설 k
    groups0, sources0 = M.GROUPS, M.SOURCES
    tag = []
    for x, y, w, gi in sources0:
        g = groups0[gi]["id"]
        if g == "dye":
            tag.append(0)
        elif g == "industry":
            tag.append(1)
        else:
            tag.append(2 + min(range(len(use)), key=lambda k: (loc[use[k]][0] - x) ** 2 + (loc[use[k]][1] - y) ** 2))
    M.GROUPS = [{"id": str(i)} for i in range(2 + len(use))]
    M.SOURCES = [(x, y, w, t) for (x, y, w, _), t in zip(sources0, tag)]
    raw, day = {}, []
    for d in M.DIRS:
        for s in M.SPEEDS:
            for p in M.PERIODS:
                c = M.simulate(H, Z, d, s, p, 1, 1)
                k = M.key(d, s, p, 1, 1)
                raw[k] = np.stack([c[0]] + [np.zeros_like(c[0])] * (len(groups0) - 1))  # mix_height 는 염색산단 몫(GI["dye"]=0)만 본다
                if p == "day":
                    day.append(c[2:])
        print(f"  풍향 {d}° 끝 ({time.time() - t0:.0f}초)", flush=True)
    M.GROUPS, M.SOURCES = groups0, sources0
    hmix, _ = M.mix_height(raw)
    ou_per = M.DYE_OER * 10.0 / (150 * M.RES * M.RES * hmix)
    gx, gy = np.meshgrid(*M.G.grid(M.OUT_RES))
    rings = [np.abs(np.hypot(gx - loc[i][0], gy - loc[i][1]) - ex.loc[i, "spread_m"]) <= M.OUT_RES for i in use]
    F = np.array(day) * ou_per  # (조건, 시설, 칸)
    target = ex.loc[use, "boundary_ou"].to_numpy(float)
    scale = np.ones(len(use))

    def boundary(sc):  # 시설마다 자기 몫만: 조건별 경계 둘레 최댓값의 가운데 값(실측은 그 시설 값이라 이웃 시설 몫은 넣지 않는다)
        return np.array([np.median([t[k][r].max() * sc[k] for t in F]) for k, r in enumerate(rings)])
    scale *= target / np.maximum(boundary(scale), 1e-9)  # 자기 몫은 세기에 비례하니 한 번에 맞는다
    got = boundary(scale)
    for k, i in enumerate(use):
        w = float(ex.loc[i, "weight"]) * scale[k]
        print(f"{ex.loc[i, 'name'][:24]}: 세기 {ex.loc[i, 'weight']} → {w:.4f}, 경계 {got[k]:.2f} OU (실측 {target[k]})")
        ex.loc[i, "weight"] = round(w, 4)
        ex.loc[i, "model_boundary_ou"] = round(float(got[k]), 2)
    ex["weight_basis"] = ex["weight_basis"].str.replace(" 비율", "", regex=False).str.replace(r"( · 확산 계산 경계값을 맞춤)?$", " · 확산 계산 경계값을 맞춤", regex=True)
    ex.to_csv(CSV, index=False, encoding="utf-8")
    print(f"공기층 높이 {hmix:.2f}m · 계산 평균 {_} · {time.time() - t0:.0f}초 · {CSV.name} 저장")


if __name__ == "__main__":
    main()

"""예보 대상(서구·북구 하단) 밖 이웃 동 → 3D 지도에 띄울 이름표 자료(prototype/data/nearby.js).

실행: .venv/bin/python scripts/export_nearby.py        (경계 원자료는 scripts/fetch_boundaries.py 로 먼저 받는다)
결과: prototype/data/nearby.js   window.SUMGIL_NEARBY = { meta, dongs: [{id, name, gu, labelAt, cells}] }

냄새가 바람을 타고 달서구·중구 쪽으로도 퍼져서, 그쪽 동 이름과 확산 단계를 지도에 함께 보여 주려는 것이다.
이 동들은 예보·제보·코치 대상이 아니다. 단계는 화면이 확산 계산 격자(data.js, 40m)에서 직접 구한다:
cells 는 그 격자에서 동 안에 드는 칸 번호를 [시작, 개수, 시작, 개수, ...]로 묶은 것이다(행 우선, r * n + c).
확산 계산(odor_model_v1.py)과 따로 둔 까닭: 이름표만 더할 때 확산을 다시 계산하지 않으려는 것이다.

데이터 라벨: 공개 데이터(브이월드 법정동 경계). 계산값이나 가정값은 없다.
"""
import json
import sys
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import box, shape

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "raw" / "boundary" / "emd_bbox.json"
OUT = ROOT / "prototype" / "data" / "nearby.js"
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402

N = int(G.L / G.OUT_RES)          # 화면 격자 칸 수(200) — data.js 의 meta.n 과 같아야 한다
MIN_AREA = 0.2e6                  # 가정값: 계산 범위 안에 0.2㎢ 이상 든 동만(가장자리에 살짝 걸친 동은 이름표가 범위 밖에 뜬다)
DOMAIN = box(-G.L / 2, -G.L / 2, G.L / 2, G.L / 2)


def runs(idx: np.ndarray) -> list[int]:
    """정렬된 칸 번호를 [시작, 개수, ...]로 묶는다."""
    out = []
    for i in idx.tolist():
        if out and out[-2] + out[-1] == i:
            out[-1] += 1
        else:
            out += [i, 1]
    return out


def main() -> None:
    c = (np.arange(N) + 0.5) * G.OUT_RES - G.L / 2
    gx, gy = np.meshgrid(c, c)  # gy 가 행(r), gx 가 열(c) → 평평하게 펴면 r * N + c
    dongs = []
    for ft in json.loads(SRC.read_text(encoding="utf-8"))["features"]:
        nm = ft["properties"]["full_nm"].split()
        g = shapely.transform(shape(ft["geometry"]), lambda p: np.column_stack(G.to_local(p[:, 0], p[:, 1])))
        g = g.buffer(0).intersection(DOMAIN)
        if g.area < MIN_AREA:
            continue
        idx = np.flatnonzero(shapely.contains_xy(g, gx, gy).ravel())
        lp = max(getattr(g, "geoms", [g]), key=lambda p: p.area).representative_point()
        dongs.append({"id": ft["properties"]["emd_cd"], "name": nm[-1], "gu": nm[1],
                      "labelAt": [round(lp.x), round(lp.y)], "cells": runs(idx)})
    meta = {"n": N, "label": "이웃 동 경계: 공개 데이터(브이월드 법정동 경계) · 단계는 화면이 확산 계산 격자에서 구한다(예보 대상 아님)"}
    OUT.write_text("window.SUMGIL_NEARBY = " + json.dumps({"meta": meta, "dongs": dongs}, ensure_ascii=False, separators=(",", ":")) + ";\n",
                   encoding="utf-8")
    print(f"{len(dongs)}개 동 → {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024}KB)")


if __name__ == "__main__":
    main()

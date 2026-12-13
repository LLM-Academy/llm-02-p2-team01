"""예보 대상(서구·북구 하단) 밖 이웃 동 → 3D 지도에 띄울 이름표 자료(prototype/data/nearby.js).

실행: .venv/bin/python scripts/export_nearby.py        (경계 원자료는 fetch_boundaries.py 와 fetch_admdong.py 로 먼저 받는다)
결과: prototype/data/nearby.js   window.SUMGIL_NEARBY = { meta, dongs: [{id, name, gu, labelAt, cells}] }

냄새가 바람을 타고 달서구·중구 쪽으로도 퍼져서, 그쪽 동 이름과 확산 단계를 지도에 함께 보여 주려는 것이다.
이 동들은 예보 보기만 한다(서버 예보는 scripts/rezone_backend_refs.py add_nearby, 제보·코치·알림 대상은 아니다). 단계는 확산 계산 격자(data.js, 40m)에서 구한다:
cells 는 그 격자에서 동 안에 드는 칸 번호를 [시작, 개수, 시작, 개수, ...]로 묶은 것이다(행 우선, r * n + c).
확산 계산(odor_model_v1.py)과 따로 둔 까닭: 이름표만 더할 때 확산을 다시 계산하지 않으려는 것이다.

동은 예보 동과 같이 행정동이다(admdongkor). 예보 동(admdong_zones.py, 바깥 경계는 법정동)이 차지한 곳은 빼서
한 칸이 예보 동과 이웃 동에 함께 들지 않는다. 계산 범위에 절반 넘게 들지 않아 예보에서 빠진 북구 동(침산2동 등)도 여기에 든다.

데이터 라벨: 공개 데이터(통계청 SGIS 행정동 경계를 가공한 admdongkor). 계산값은 없고, 가정값은 MIN_AREA 하나다.
"""
import json
import sys
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import box, shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "raw" / "boundary" / "admdong_bbox.json"
OUT = ROOT / "prototype" / "data" / "nearby.js"
sys.path.insert(0, str(ROOT / "scripts"))
import admdong_zones  # noqa: E402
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


def build() -> dict:
    c = (np.arange(N) + 0.5) * G.OUT_RES - G.L / 2
    gx, gy = np.meshgrid(c, c)  # gy 가 행(r), gx 가 열(c) → 평평하게 펴면 r * N + c
    zones = admdong_zones.forecast(G.geom_to_local, DOMAIN, G.ZONE_MIN_COVER)
    taken, skip = unary_union([z["geom"] for z in zones]), {z["code"] for z in zones}
    fc = json.loads(SRC.read_text(encoding="utf-8"))
    dongs = []
    for ft in fc["features"]:
        p = ft["properties"]
        if p["adm_cd2"] in skip:  # 예보 동은 data.js 에 있다
            continue
        g = G.geom_to_local(shape(ft["geometry"])).buffer(0).intersection(DOMAIN).difference(taken)
        if g.area < MIN_AREA:
            continue
        idx = np.flatnonzero(shapely.contains_xy(g, gx, gy).ravel())
        lp = max(getattr(g, "geoms", [g]), key=lambda q: q.area).representative_point()
        code = p["adm_cd2"]
        dongs.append({"id": code[:8] if code.endswith("00") else code, "name": p["adm_nm"].split()[-1].replace(",", "·"), "gu": p["sggnm"],  # 이름의 쉼표(두류1,2동)는 가운뎃점으로
                      "labelAt": [round(lp.x), round(lp.y)], "cells": runs(idx)})
    meta = {"n": N, "label": f"이웃 동 경계: 공개 데이터(행정동 · 통계청 SGIS 행정동 경계를 가공한 admdongkor {fc['meta']['version']}, CC BY 4.0) · "
                             "단계는 화면이 확산 계산 격자에서 구한다(예보 대상 아님)"}
    return {"meta": meta, "dongs": dongs}


def main() -> None:
    data = build()
    OUT.write_text("window.SUMGIL_NEARBY = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    print(f"{len(data['dongs'])}개 동 → {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024}KB)")


if __name__ == "__main__":
    main()

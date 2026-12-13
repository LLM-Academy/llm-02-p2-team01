"""예보 대상(서구·북구 하단) 밖 이웃 동 → 3D 지도에 띄울 이름표 자료(prototype/data/nearby.js).

실행: .venv/bin/python scripts/export_nearby.py        (경계 원자료는 fetch_boundaries.py 와 fetch_admdong.py 로 먼저 받는다)
결과: prototype/data/nearby.js   window.SUMGIL_NEARBY = { meta, dongs: [{id, name, gu, labelAt, cells, server, (split), (ri, up)}] }

냄새가 바람을 타고 달서구·중구·다사읍 쪽으로도 퍼져서, 그쪽 동 이름과 확산 단계를 지도에 함께 보여 주려는 것이다.
이 동들은 예보 보기만 한다(서버 예보는 scripts/rezone_backend_refs.py add_nearby, 제보·코치·알림 대상은 아니다). 단계는 확산 계산 격자(data.js, 40m)에서 구한다:
cells 는 그 격자에서 동 안에 드는 칸 번호를 [시작, 개수, 시작, 개수, ...]로 묶은 것이다(행 우선, r * nx + c).
확산 계산(odor_model_v1.py)과 따로 둔 까닭: 이름표만 더할 때 확산을 다시 계산하지 않으려는 것이다.

server: DB 동 표(zones)에 있는 동이다. 서버 예보 모델에는 이 동만 넣는다(add_nearby).
  예보 표(forecasts.zone_id)가 동 표를 참조해서, 표에 없는 동이 모델에 들어가면 예보를 한꺼번에 넣다가 새로 고침 전체가 실패한다.
  동 표에 든 동은 supabase/migrations 의 insert 문에서 읽는다. 표에 없는 동(범위를 넓혀 새로 든 동, 리)은 화면이 격자 단계만 보여 준다.

동은 예보 동과 같이 행정동이다(admdongkor). 예보 동(admdong_zones.py, 바깥 경계는 법정동)이 차지한 곳은 빼서
한 칸이 예보 동과 이웃 동에 함께 들지 않는다. 계산 범위에 절반 넘게 들지 않아 예보에서 빠진 북구 동(침산2동 등)도 여기에 든다.

읍·면을 법정리로 나눠 보여 주는 곳(다사읍, 2026-12-12 결정)은 읍 이름표 대신 리 이름표를 넣는다(ri: true, gu 는 "달성군 다사읍").
리 경계는 브이월드 법정리 경계(data/raw/map_tiles/<칸>/ri.json, scripts/fetch_map_tile.py)다. 리는 예보 동이 아니다(이름과 격자 단계만).
읍 자체(split: true)도 남긴다. 이름표는 띄우지 않지만 서버가 읍 단위로 예보하고, 리를 누르면 그 읍(up)의 예보를 연다.
읍의 칸은 리와 겹쳐도 된다(읍 이름표가 없어서다). 나머지 동과 리는 한 칸이 한 곳에만 든다.

데이터 라벨: 공개 데이터(통계청 SGIS 행정동 경계를 가공한 admdongkor, 브이월드 법정리 경계). 계산값은 없고, 가정값은 MIN_AREA 하나다.
"""
import json
import re
import sys
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import box, shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "raw" / "boundary" / "admdong_bbox.json"
OUT = ROOT / "prototype" / "data" / "nearby.js"
MIGRATIONS = ROOT / "supabase" / "migrations"
sys.path.insert(0, str(ROOT / "scripts"))
import admdong_zones  # noqa: E402
import geo_local as G  # noqa: E402

NX, NY = G.size(G.OUT_RES)        # 화면 격자 칸 수(400 × 240) — data.js 의 meta.nx·ny 와 같아야 한다
MIN_AREA = 0.2e6                  # 가정값: 계산 범위 안에 0.2㎢ 이상 든 동만(가장자리에 살짝 걸친 동은 이름표가 범위 밖에 뜬다)
DOMAIN = box(*G.box())


def runs(idx: np.ndarray) -> list[int]:
    """정렬된 칸 번호를 [시작, 개수, ...]로 묶는다."""
    out = []
    for i in idx.tolist():
        if out and out[-2] + out[-1] == i:
            out[-1] += 1
        else:
            out += [i, 1]
    return out


def db_zone_ids(folder: Path = MIGRATIONS) -> set[str]:
    """DB 동 표(zones)에 넣은 동 번호. 마이그레이션의 'insert into public.zones ... ;' 묶음에서 첫 값만 읽는다.
    동 표에서 줄을 지우는 마이그레이션은 아직 없다(옛 법정동은 active = false 로 남긴다)."""
    ids = set()
    for f in sorted(folder.glob("*.sql")):
        for block in re.findall(r"insert\s+into\s+public\.zones\b.*?;", f.read_text(encoding="utf-8"), re.I | re.S):
            ids |= set(re.findall(r"\(\s*'(\d+)'\s*,", block))
    return ids


def ri_areas() -> list[dict]:
    """법정리 경계(칸마다 받은 ri.json) → [{id, name, gu("달성군 다사읍"), geom(로컬)}]. 여러 조각이면 가장 큰 조각만."""
    out = []
    for name in G.RAW_PARTS:
        path = None if name == "main" else G.part_dir(name) / "ri.json"
        if not path or not path.exists():
            continue
        for ft in json.loads(path.read_text(encoding="utf-8"))["features"]:
            p = ft["properties"]
            g = G.geom_to_local(shape(ft["geometry"])).buffer(0)
            out.append({"id": p["li_cd"], "name": p["li_kor_nm"], "gu": " ".join(p["full_nm"].split()[1:3]),
                        "geom": max(getattr(g, "geoms", [g]), key=lambda q: q.area)})
    return sorted(out, key=lambda a: a["name"])


def label(g, gx, gy, used) -> tuple[list[int], list[int]]:
    """도형 → (이름표 자리, 안에 드는 칸 묶음). 앞서 다른 동·리가 가진 칸(used)은 빼고, 가져간 칸을 used 에 적는다.
    리 경계(브이월드)와 행정동 경계(통계청)는 가장자리가 조금씩 달라 한 칸이 두 곳에 들 수 있어서다."""
    idx = np.flatnonzero(shapely.contains_xy(g, gx, gy).ravel())
    idx = idx[~used[idx]]
    used[idx] = True
    lp = max(getattr(g, "geoms", [g]), key=lambda q: q.area).representative_point()
    return [round(lp.x), round(lp.y)], runs(idx)


def build() -> dict:
    gx, gy = np.meshgrid(*G.grid(G.OUT_RES))  # gy 가 행(r), gx 가 열(c) → 평평하게 펴면 r * NX + c
    zones = admdong_zones.forecast(G.geom_to_local, DOMAIN, G.ZONE_MIN_COVER)
    taken, skip = unary_union([z["geom"] for z in zones]), {z["code"] for z in zones}
    fc = json.loads(SRC.read_text(encoding="utf-8"))
    ris, db = ri_areas(), db_zone_ids()
    by_ri = {a["gu"].split()[-1] for a in ris}  # 리로 나눠 보여 주는 읍·면(다사읍)
    dongs, used, up = [], np.zeros(NX * NY, bool), {}
    for ft in fc["features"]:
        p = ft["properties"]
        name = p["adm_nm"].split()[-1].replace(",", "·")  # 이름의 쉼표(두류1,2동)는 가운뎃점으로
        if p["adm_cd2"] in skip:  # 예보 동은 data.js 에 있다
            continue
        g = G.geom_to_local(shape(ft["geometry"])).buffer(0).intersection(DOMAIN).difference(taken)
        if g.area < MIN_AREA:
            continue
        split = name in by_ri  # 리로 나눈 읍: 이름표 없이 칸만 가지므로 리와 칸이 겹쳐도 된다(used 를 건드리지 않는다)
        at, cells = label(g, gx, gy, used.copy() if split else used)
        code = p["adm_cd2"]
        zid = code[:8] if code.endswith("00") else code
        dongs.append({"id": zid, "name": name, "gu": p["sggnm"], "labelAt": at, "cells": cells, "server": zid in db} | ({"split": True} if split else {}))
        if split:
            up[name] = zid
    for a in ris:
        g = a["geom"].intersection(DOMAIN).difference(taken)
        if g.area < MIN_AREA:
            continue
        at, cells = label(g, gx, gy, used)
        dongs.append({"id": a["id"], "name": a["name"], "gu": a["gu"], "labelAt": at, "cells": cells, "server": a["id"] in db, "ri": True}
                     | ({"up": up[a["gu"].split()[-1]]} if a["gu"].split()[-1] in up else {}))
    meta = {"nx": NX, "ny": NY, "label": f"이웃 동 경계: 공개 데이터(행정동 · 통계청 SGIS 행정동 경계를 가공한 admdongkor {fc['meta']['version']}, CC BY 4.0"
                                         + (", 다사읍 법정리 · 브이월드 법정리 경계" if ris else "") + ") · "
                                         "단계는 확산 계산 격자에서 구한다(서비스 지역 밖, 예보 보기만)"}
    return {"meta": meta, "dongs": dongs}


def main() -> None:
    data = build()
    OUT.write_text("window.SUMGIL_NEARBY = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    n_ri = sum(1 for d in data["dongs"] if d.get("ri"))
    n_db = sum(1 for d in data["dongs"] if d["server"])
    print(f"{len(data['dongs']) - n_ri}개 동 · {n_ri}개 리 (DB 동 표에 있는 곳 {n_db}) → {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024}KB)")


if __name__ == "__main__":
    main()

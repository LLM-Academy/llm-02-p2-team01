"""하천 면: 브이월드 하천 면(LT_C_WKMSTRM)을 쓰되, 낙동강만 OpenStreetMap 물 면으로 바꿔 준다.

실행: .venv/bin/python scripts/river_water.py --refresh   (OpenStreetMap 에서 낙동강 물 면을 다시 받는다)
원자료: data/raw/osm/nakdong_water.json   Overpass API 응답 중 낙동강만(받은 날짜·범위 포함)

- 왜: 브이월드 하천 면의 낙동강은 강 전체(15,031ha)를 한 면으로 거칠게 그린 것이다.
  계산 범위 안 148ha(꼭짓점 52개)가 실제 강폭을 따라가지 않아, 다사읍 남쪽 낙동강의 절반 넘게가 풀색·맨땅색으로 칠해지고
  금호강이 만나는 곳의 모래톱이 물로 칠해졌다(2026-12-16 브이월드 위성 사진과 비교, research/1216/1216_map_alignment_check_note.md).
  OpenStreetMap 의 낙동강 물 면(natural=water, water=river)은 양쪽 물가를 따라 그려져 있다(계산 범위 안 225ha, 꼭짓점 401개).
- 받은 범위(BOX: 둘레 바닥 그림 28km 네모의 서쪽 부분) 안에서만 바꾸고, 그 밖의 낙동강과 다른 하천은 브이월드 면 그대로 둔다.
- 쓰는 곳: 확산 모델의 물 면·지도 물 색(odor_model_v1.py), 다리 고르기(export_layers.py),
  둘레 바닥 그림(export_context.py), 강 한가운데 둘레 건물 빼기(export_outer.py). 모두 같은 면을 쓴다.
- 자료: OpenStreetMap(© OpenStreetMap contributors, ODbL). 키가 필요 없는 공개 API(Overpass)를 한 번 부르고 결과를 저장해 둔다.
- 강 가운데 섬(하중도)은 물 면에서 뺀다(ISLETS, 원자료 data/raw/osm/river_islets.json, OpenStreetMap API 로 받는다).
  브이월드 금호강 면은 노곡동 쪽 금호꽃섬(29ha, 꽃밭·산책로가 있는 공원)까지 물로 칠해, 섬 안 산책로가 강 위에 그려졌다.
"""
import argparse
import datetime as dt
import json
import sys
import time
from functools import lru_cache
from pathlib import Path

import numpy as np
import requests
import shapely.geometry as sg
from shapely.ops import linemerge, polygonize, unary_union

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import geo_local as G  # noqa: E402

RAW = ROOT / "data" / "raw" / "osm" / "nakdong_water.json"
OVERPASS = "https://overpass-api.de/api/interpreter"
NAME = "낙동강"
ISLETS_RAW = ROOT / "data" / "raw" / "osm" / "river_islets.json"
OSM_WAY = "https://api.openstreetmap.org/api/0.6/way/{id}/full"
ISLETS = {32527698: "금호꽃섬"}  # 물 면에서 뺄 섬(OpenStreetMap way 번호: 이름). 금호강 하중도(노곡동 쪽, place=islet)
BOX = (-14300.0, -14300.0, -2000.0, 14300.0)  # 바꾸는 범위(지도 좌표 m): 둘레 바닥 그림(±14,000m + 300m) 서쪽, 낙동강이 지나는 곳


def box_lonlat() -> tuple[float, float, float, float]:
    """BOX 를 경위도 네모(서, 남, 동, 북)로. 지도 좌표 네모의 네 모서리를 모두 덮는다."""
    x0, y0, x1, y1 = BOX
    lon, lat = G.to_lonlat(np.array([x0, x1, x1, x0]), np.array([y0, y0, y1, y1]))
    return float(lon.min()), float(lat.min()), float(lon.max()), float(lat.max())


def fetch() -> dict:
    """Overpass 에서 BOX 에 걸친 강 물 면을 받아 낙동강만 남겨 저장한다."""
    w, s, e, n = box_lonlat()
    bb = f"{s:.5f},{w:.5f},{n:.5f},{e:.5f}"
    q = f"""[out:json][timeout:120];
(
  way["natural"="water"]["water"="river"]["name"="{NAME}"]({bb});
  relation["natural"="water"]["water"="river"]["name"="{NAME}"]({bb});
);
out geom;"""
    for i in range(4):  # 공개 서버라 잠깐 바쁠 때(502·504·429)가 있어 기다렸다 다시 부른다
        r = requests.post(OVERPASS, data={"data": q}, timeout=180, headers={"User-Agent": "sumgil-prototype/0.1 (student project)"})
        if r.status_code not in (429, 502, 503, 504):
            break
        time.sleep(20 * (i + 1))
    r.raise_for_status()
    j = r.json()
    out = {"source": "OpenStreetMap (© OpenStreetMap contributors, ODbL), Overpass API",
           "fetched": dt.date.today().isoformat(), "bbox_lonlat": [w, s, e, n],
           "elements": [el for el in j["elements"] if el.get("tags", {}).get("name") == NAME]}
    RAW.parent.mkdir(parents=True, exist_ok=True)
    RAW.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def _line(geom: list[dict]) -> sg.LineString:
    return sg.LineString([(p["lon"], p["lat"]) for p in geom])


def water_of(elements: list[dict]):
    """OSM 요소(닫힌 길, 여러 조각 다각형 관계)를 경위도 면 하나로 합친다. 관계는 바깥 고리에서 안쪽 고리(섬)를 뺀다."""
    out = []
    for el in elements:
        if el["type"] == "way":
            ln = _line(el["geometry"])
            if ln.is_closed and len(ln.coords) >= 4:
                out.append(sg.Polygon(ln.coords).buffer(0))
            continue
        ways = [m for m in el.get("members", []) if m["type"] == "way" and m.get("geometry")]
        outer = [_line(m["geometry"]) for m in ways if m.get("role", "outer") in ("outer", "")]
        inner = [_line(m["geometry"]) for m in ways if m.get("role") == "inner"]
        g = unary_union(list(polygonize(linemerge(outer))))
        if inner:
            g = g.difference(unary_union(list(polygonize(linemerge(inner)))))
        out.append(g.buffer(0))
    return unary_union(out) if out else sg.Polygon()


@lru_cache(maxsize=1)
def nakdong():
    """받아 둔 낙동강 물 면(경위도)과 바꾸는 네모(경위도). 원자료가 없으면 None."""
    if not RAW.exists():
        return None
    j = json.loads(RAW.read_text(encoding="utf-8"))
    g = water_of(j["elements"])
    return (g, sg.box(*j["bbox_lonlat"])) if not g.is_empty else None


def fetch_islets() -> dict:
    """ISLETS 의 섬 모양을 OpenStreetMap API 에서 받아 저장한다."""
    import xml.etree.ElementTree as ET
    out = []
    for wid, name in ISLETS.items():
        r = requests.get(OSM_WAY.format(id=wid), headers={"User-Agent": "sumgil-odor-map (research)"}, timeout=60)
        r.raise_for_status()
        root = ET.fromstring(r.content)
        nodes = {n.get("id"): [float(n.get("lon")), float(n.get("lat"))] for n in root.findall("node")}
        way = root.find("way")
        out.append({"id": wid, "name": name, "version": int(way.get("version")), "timestamp": way.get("timestamp"),
                    "lonlat": [nodes[nd.get("ref")] for nd in way.findall("nd")]})
        time.sleep(1)
    j = {"source": "OpenStreetMap API 0.6 (© OpenStreetMap contributors, ODbL)", "fetched": dt.date.today().isoformat(), "islets": out}
    ISLETS_RAW.parent.mkdir(parents=True, exist_ok=True)
    ISLETS_RAW.write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
    return j


@lru_cache(maxsize=1)
def islets():
    """물 면에서 뺄 섬(경위도 면). 원자료가 없으면 None."""
    if not ISLETS_RAW.exists():
        return None
    j = json.loads(ISLETS_RAW.read_text(encoding="utf-8"))
    g = unary_union([sg.Polygon(i["lonlat"]).buffer(0) for i in j["islets"]])
    return None if g.is_empty else g


def features(path: Path) -> list[dict]:
    """브이월드 하천 면 파일(GeoJSON)의 features. 낙동강은 받은 네모 안을 OpenStreetMap 물 면으로 바꾸고(밖은 브이월드 그대로),
    강 가운데 섬(ISLETS)은 물 면에서 뺀다."""
    feats = _features(path)
    isl = islets()
    if isl is None:
        return feats
    out = []
    for ft in feats:
        g = sg.shape(ft["geometry"])
        if g.intersects(isl):
            g = g.buffer(0).difference(isl)
            if g.is_empty:
                continue
            ft = {**ft, "geometry": sg.mapping(g)}
        out.append(ft)
    return out


def _features(path: Path) -> list[dict]:
    feats = json.loads(path.read_text(encoding="utf-8"))["features"]
    osm = nakdong()
    if osm is None:
        return feats
    water, box = osm
    out = []
    for ft in feats:
        if ft["properties"].get("riv_nm") != NAME:
            out.append(ft)
            continue
        rest = sg.shape(ft["geometry"]).buffer(0).difference(box)
        if not rest.is_empty:
            out.append({**ft, "geometry": sg.mapping(rest)})
    out.append({"type": "Feature", "properties": {"riv_nm": NAME, "source": "OpenStreetMap"}, "geometry": sg.mapping(water.intersection(box))})
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--refresh", action="store_true", help="OpenStreetMap 에서 다시 받는다")
    a = ap.parse_args()
    j = fetch() if a.refresh or not RAW.exists() else json.loads(RAW.read_text(encoding="utf-8"))
    k = fetch_islets() if a.refresh or not ISLETS_RAW.exists() else json.loads(ISLETS_RAW.read_text(encoding="utf-8"))
    for i in k["islets"]:
        print(f"섬 {i['name']}(way {i['id']}): {G.geom_to_local(sg.Polygon(i['lonlat'])).area / 1e4:,.1f}ha · 받은 날 {k['fetched']} → {ISLETS_RAW.relative_to(ROOT)}")
    g = G.geom_to_local(water_of(j["elements"]))
    dom = sg.box(*G.box())
    print(f"{NAME}: 요소 {len(j['elements'])}개 · 받은 날 {j['fetched']} · 물 면 {g.area / 1e4:,.0f}ha · 계산 범위 안 {g.intersection(dom).area / 1e4:,.0f}ha → {RAW.relative_to(ROOT)}")

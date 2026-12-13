"""예보 동 구역(행정동) 경계를 만든다. 확산 모델(odor_model_v1.py)과 이웃 동 이름표(export_nearby.py)가 불러 쓴다.

바깥 경계는 브이월드 법정동 경계(data/raw/boundary/emd_bbox.json)를 쓴다.
행정동 자료(data/raw/boundary/admdong_bbox.json, admdongkor)는 한 법정동이 여러 행정동으로 나뉘는 곳
(내당·비산·평리·침산)의 안쪽 선에만 쓴다.

까닭(2026-12-12 비교): admdongkor 선은 구 경계와 강가에서 법정동 경계와 최대 274m 어긋난다.
법정동 바깥에 맞추면 지금 지도(구 경계선, 하천, 다사읍 리 경계)와 빈틈없이 맞는다.
서구청 면적표와도 더 가깝다(상중이동: 서구청 6.71㎢, 법정동 바깥 6.69㎢, admdongkor 그대로 6.78㎢).

법정동 → 행정동 표(DONG_MAP)의 근거
- 서구: 서구청 '위치와 면적' https://www.dgs.go.kr/portal/contents.do?mid=0101040000
- 북구 하단: research/1209/1209_data_list_note.md

데이터 라벨: 공개 데이터(브이월드 법정동 경계 + admdongkor 행정동 경계). 계산값이나 가정값은 없다.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EMD = ROOT / "data" / "raw" / "boundary" / "emd_bbox.json"
ADM = ROOT / "data" / "raw" / "boundary" / "admdong_bbox.json"

# (구, 법정동들, 행정동들). 행정동이 하나면 법정동을 합친 것이 그 행정동이다. 여럿이면 그 법정동을 admdongkor 선으로 나눈다.
DONG_MAP = [
    ("서구", ["내당동"], ["내당1동", "내당2·3동", "내당4동"]),
    ("서구", ["비산동"], ["비산1동", "비산2·3동", "비산4동", "비산5동", "비산6동", "비산7동"]),
    ("서구", ["평리동"], ["평리1동", "평리2동", "평리3동", "평리4동", "평리5동", "평리6동"]),
    ("서구", ["상리동", "중리동", "이현동"], ["상중이동"]),
    ("서구", ["원대동1가", "원대동2가", "원대동3가"], ["원대동"]),
    ("북구", ["고성동1가", "고성동2가", "고성동3가"], ["고성동"]),
    ("북구", ["노원동1가", "노원동2가", "노원동3가"], ["노원동"]),
    ("북구", ["노곡동", "매천동", "팔달동", "금호동", "사수동"], ["관문동"]),
    ("북구", ["침산동"], ["침산1동", "침산2동", "침산3동"]),
]


def zone_id(code10: str) -> str:
    """행정안전부 행정기관코드 10자리 → 동 id 8자리. 이 지역 행정동은 모두 끝 두 자리가 00 이라 앞 8자리로 겹치지 않는다."""
    if len(code10) != 10 or not code10.endswith("00"):
        raise ValueError(f"행정기관코드가 00 으로 끝나지 않습니다: {code10}")
    return code10[:8]


def areal(g):
    """넓이가 있는 조각만 남긴다.

    겹치기·합치기 결과에 넓이 0인 선이나 점이 섞이면 도형 모음(GeometryCollection)이 되고, shapely 는 그 boundary 를 None 으로 준다.
    선이 섞이는지는 좌표 소수점 끝자리에 달려 있어 컴퓨터마다 다르다(2026-12-13, ±1e-12 m 로 재현)."""
    if g.geom_type != "GeometryCollection":
        return g
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    return unary_union([p for p in g.geoms if p.area > 0]) if any(p.area > 0 for p in g.geoms) else Polygon()


def split(group, pieces: dict) -> dict:
    """법정동 무리(group)를 행정동 조각(pieces: 이름 → 도형)으로 나눈다. 빈틈과 겹침 없이 group 을 꼭 채운다.

    조각을 group 안으로 자르고, 어느 조각에도 안 든 자투리는 가장 길게 맞닿은 조각에(안 닿으면 가장 가까운 조각에) 붙인다."""
    from shapely.ops import unary_union
    parts = {n: areal(g.intersection(group)) for n, g in pieces.items()}
    left = group.difference(unary_union(list(parts.values())))
    for p in getattr(left, "geoms", [left]):
        if p.is_empty or p.area <= 0:
            continue
        near = p.buffer(0.5)
        touch = {n: parts[n].boundary.intersection(near).length for n in parts}
        best = max(touch, key=touch.get) if max(touch.values()) > 0 else min(parts, key=lambda n: parts[n].distance(p))
        parts[best] = areal(parts[best].union(p))
    return parts


def build(to_local, emd_path: Path = EMD, adm_path: Path = ADM) -> list[dict]:
    """→ [{id(8자리), code(10자리), name, gu, legal(법정동 이름들), geom(로컬 좌표, 계산 범위로 자르기 전)}]  DONG_MAP 순서."""
    import shapely.geometry as sg
    from shapely.ops import unary_union
    emd = {}
    for ft in json.loads(emd_path.read_text(encoding="utf-8"))["features"]:
        nm = ft["properties"]["full_nm"].split()
        emd[(nm[1], nm[-1])] = to_local(sg.shape(ft["geometry"])).buffer(0)
    adm = {}
    for ft in json.loads(adm_path.read_text(encoding="utf-8"))["features"]:
        p = ft["properties"]
        if not p["adm_nm"].startswith("대구광역시 "):  # 계산 범위에 걸친 다른 시·도(칠곡군)는 이웃 동 이름표에만 쓴다
            continue
        adm[(p["sggnm"], p["adm_nm"].split()[-1])] = (p["adm_cd2"], to_local(sg.shape(ft["geometry"])).buffer(0))
    out = []
    for gu, legal, names in DONG_MAP:
        group = unary_union([emd[(gu, n)] for n in legal])
        geoms = {names[0]: group} if len(names) == 1 else split(group, {n: adm[(gu, n)][1] for n in names})
        for n in names:
            code = adm[(gu, n)][0]
            out.append({"id": zone_id(code), "code": code, "name": n, "gu": gu, "legal": legal, "geom": geoms[n]})
    return out


def forecast(to_local, dom, min_cover: float, emd_path: Path = EMD, adm_path: Path = ADM) -> list[dict]:
    """build() 가운데 예보 동만 고른다: 동 넓이의 min_cover 이상이 계산 범위(dom)에 든 동. cover(0~1)를 더해 돌려준다.

    절반도 안 든 동은 그 동을 대표한다고 할 수 없어 뺀다(침산2동은 0.5%만 든다)."""
    out = []
    for d in build(to_local, emd_path, adm_path):
        cover = d["geom"].intersection(dom).area / d["geom"].area
        if cover >= min_cover:
            out.append({**d, "cover": cover})
    return out

"""행정동으로 바꾼 뒤, 옛 법정동 번호가 남은 주민의 집 동을 저장된 약 100m 좌표로 새 행정동에 옮긴다.

실행: python -X utf8 scripts/rezone_homes.py           (바꿀 것만 보여 준다. DB는 바꾸지 않는다)
      python -X utf8 scripts/rezone_homes.py --apply   (공용 DB 의 profiles.home_zone_id 를 바꾼다. 확인받은 뒤에만)

- 옛 동이 새 동 하나에 그대로 들어가는 곳은 마이그레이션(20261213090000_zones_admin_dong.sql)이 이미 옮겼다.
  여기서는 여러 행정동으로 나뉜 옛 동(내당·비산·평리·침산)에 사는 주민만 본다.
- 좌표가 어느 새 동에도 들지 않으면(침산2동처럼 예보 밖) 동을 비운다. 그 주민 화면에는 "서비스 지역 밖"으로 보인다.
- 좌표는 약 100m 로 줄인 값이라 동 경계 근처는 틀릴 수 있다. 주민이 집 주소를 다시 넣으면 공식 행정동 코드로 다시 정해진다.
- 개인정보: 주민 아이디·좌표는 출력하지 않고 동별 사람 수만 보여 준다.
"""
import sys
from collections import Counter
from pathlib import Path

from shapely.geometry import Point

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import geo_local as G  # noqa: E402
from scripts.rezone_backend_refs import load_data_js, zone_geom  # noqa: E402

SPLIT = {"27170101": "내당동", "27170102": "비산동", "27170103": "평리동", "27230106": "침산동"}  # 여러 행정동으로 나뉜 옛 동


def new_zone(lat: float, lon: float, zones: list) -> str | None:
    p = Point(*G.to_local(lon, lat))
    return next((zid for zid, g in zones if g.contains(p)), None)


def plan(rows: list[dict], zones: list) -> list[tuple[str, str, str | None]]:
    """[(주민 id, 옛 동, 새 동 또는 None)]. 나뉜 옛 동에 살고 좌표가 있는 주민만."""
    return [(r["id"], r["home_zone_id"], new_zone(r["home_lat"], r["home_lon"], zones))
            for r in rows if r["home_zone_id"] in SPLIT and r["home_lat"] is not None]


def main() -> None:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    from backend.db import get_db, pages
    db = get_db()
    data = load_data_js()
    zones = [(z["id"], zone_geom(z)) for z in data["zones"]]
    name = {z["id"]: z["name"] for z in data["zones"]}
    rows = pages(db.table("profiles").select("id,home_zone_id,home_lat,home_lon").in_("home_zone_id", list(SPLIT)).order("id"))
    todo = plan(rows, zones)
    print(f"나뉜 옛 동에 사는 주민 {len(rows)}명, 좌표로 옮길 주민 {len(todo)}명")
    for (old, new), n in sorted(Counter((o, w) for _, o, w in todo).items(), key=str):
        print(f"  {SPLIT[old]} → {name.get(new, '예보 밖(동 비움)')}: {n}명")
    if "--apply" not in sys.argv:
        print("바꾸지 않았어요. 바꾸려면 --apply 를 붙여 다시 실행해요.")
        return
    for uid, _, new in todo:
        db.table("profiles").update({"home_zone_id": new}).eq("id", uid).execute()
    print(f"{len(todo)}명의 집 동을 바꿨어요.")


if __name__ == "__main__":
    main()

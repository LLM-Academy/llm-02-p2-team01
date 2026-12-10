"""주민 계정: 카카오 로그인(Supabase Auth)과 우리 집 위치.

- 로그인은 화면이 Supabase Auth로 하고, 받은 토큰을 Authorization 헤더로 보낸다. 서버는 토큰으로 사용자를 확인한다.
- 주소 글자는 저장하지 않는다. 동, 약 100m로 줄인 좌표, 같은 집 확인용 HMAC 값만 남긴다.
- 주소가 오류 문구나 로그에 남지 않게, 바깥 API 오류는 종류만 알린다.
"""
import hashlib
import hmac
import os
import re

import requests
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from backend.db import get_db

router = APIRouter(prefix="/api")
VWORLD_URL = "https://api.vworld.kr/req/address"


def current_user_id(authorization: str | None) -> str:
    token = (authorization or "").removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(401, "로그인이 필요해요.")
    try:
        return get_db().auth.get_user(token).user.id
    except Exception:
        raise HTTPException(401, "로그인이 만료됐어요. 다시 로그인해 주세요.") from None


def zone_of(structure: dict, zones: list[dict]) -> dict | None:
    """브이월드 주소 구조에서 동을 찾는다. 지번은 법정동 코드, 도로명은 구·동 이름으로 찾는다."""
    code = (structure.get("level4LC") or "")[:8]
    for z in zones:
        if z["id"] == code or (z["gu"] == structure.get("level2") and z["name"] in (structure.get("level3"), structure.get("level4L"))):
            return z
    return None


def household_key(refined: str, detail: str) -> str:
    """같은 집이면 같은 값. 주소를 되돌릴 수 없게 서버 비밀값으로 HMAC 한다."""
    text = re.sub(r"\s+", "", f"{refined}|{detail}").lower()
    return hmac.new(os.environ["HOUSEHOLD_SECRET"].encode(), text.encode(), hashlib.sha256).hexdigest()


def geocode(address: str) -> dict | None:
    # "비산동 1708-3"처럼 동·가 뒤에 번지가 오면 지번 주소라 지번으로 먼저 찾는다
    kinds = ("parcel", "road") if re.search(r"(동|가)\s*\d", address) else ("road", "parcel")
    for kind in kinds:
        try:
            r = requests.get(VWORLD_URL, timeout=10, params={
                "service": "address", "request": "getcoord", "version": "2.0", "crs": "epsg:4326", "address": address,
                "refine": "true", "simple": "false", "format": "json", "type": kind, "key": os.environ["VWORLD_KEY"]})
            res = r.json()["response"]
        except Exception:
            raise HTTPException(502, "주소 확인 서비스에 연결하지 못했어요. 잠시 뒤 다시 해 주세요.") from None
        if res.get("status") == "OK":
            return res
    return None


class Home(BaseModel):
    address: str = Field(min_length=4, max_length=200)  # 도로명이나 지번 주소
    detail: str = Field(default="", max_length=50)       # 동·호. 같은 집 확인에만 쓴다


def home_out(row: dict | None, zones: list[dict]) -> dict | None:
    """서비스 지역(서구·북구 하단) 밖의 집이면 zone_id 등이 None 이고 in_service 가 False 다."""
    if not row or row.get("home_lat") is None:
        return None
    z = next((z for z in zones if z["id"] == row.get("home_zone_id")), {})
    return {"zone_id": z.get("id"), "zone_name": z.get("name"), "gu": z.get("gu"), "in_service": bool(z),
            "lat": row["home_lat"], "lon": row["home_lon"]}


def all_zones() -> list[dict]:
    return get_db().table("zones").select("id, name, gu").execute().data


@router.get("/config")
def config():
    """화면이 로그인할 때 쓰는 공개 값. 비밀 키는 넣지 않는다."""
    return {"supabaseUrl": os.environ["SUPABASE_URL"], "publishableKey": os.environ["SUPABASE_PUBLISHABLE_KEY"]}


@router.get("/me")
def me(authorization: str | None = Header(None)):
    uid = current_user_id(authorization)
    rows = get_db().table("profiles").select("home_zone_id, home_lat, home_lon").eq("id", uid).execute().data
    return {"home": home_out(rows[0] if rows else None, all_zones())}


@router.put("/me/home")
def set_home(body: Home, authorization: str | None = Header(None)):
    uid = current_user_id(authorization)
    res = geocode(body.address)
    if not res:
        raise HTTPException(422, "주소를 찾지 못했어요. 도로명이나 지번 주소로 다시 써 주세요.")
    zones = all_zones()
    z = zone_of(res["refined"]["structure"], zones) or {}  # 서비스 지역 밖이어도 저장한다. 그때는 동을 비운다
    point = res["result"]["point"]
    row = {"id": uid, "home_zone_id": z.get("id"), "home_lat": round(float(point["y"]), 3), "home_lon": round(float(point["x"]), 3),
           "household_key": household_key(res["refined"]["text"], body.detail)}
    get_db().table("profiles").upsert(row).execute()  # role은 넣지 않는다: 주민이 스스로 구청 담당자가 될 수 없게
    return {"home": home_out(row, zones)}

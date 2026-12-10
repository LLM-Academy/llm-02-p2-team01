"""주민 계정: 이메일·카카오 로그인(Supabase Auth), 회원가입, 우리 집 위치.

- 이메일 가입은 서버(/api/signup)가 계정과 집 위치를 한 번에 만든다. 로그인은 화면이 Supabase Auth로 직접 한다.

- 로그인은 화면이 Supabase Auth로 하고, 받은 토큰을 Authorization 헤더로 보낸다. 서버는 토큰으로 사용자를 확인한다.
- 주소 글자는 저장하지 않는다. 동, 약 100m로 줄인 좌표, 같은 집 확인용 HMAC 값만 남긴다.
- 주소가 오류 문구나 로그에 남지 않게, 바깥 API 오류는 종류만 알린다.
"""
import hashlib
import hmac
import os
import re
from datetime import datetime, timezone
from functools import lru_cache

import requests
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from backend.db import get_db

router = APIRouter(prefix="/api")
CONSENT_VERSION = "2026-12-10"  # 위치정보 동의 약관 판. 화면(prototype/auth.js 의 VER)과 같아야 하고, 약관이 바뀌면 둘 다 올린다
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
    rows = get_db().table("profiles").select("home_zone_id, home_lat, home_lon, location_consent_version").eq("id", uid).execute().data
    row = rows[0] if rows else None
    return {"home": home_out(row, all_zones()), "consent_ok": bool(row) and row.get("location_consent_version") == CONSENT_VERSION}


@router.post("/me/consent")
def consent(authorization: str | None = Header(None)):
    """위치정보 수집·이용 동의(지금 약관 판)를 남긴다. 화면의 동의 창에서 "동의하고 계속"을 누르면 부른다."""
    uid = current_user_id(authorization)
    get_db().table("profiles").update({"location_consent_version": CONSENT_VERSION,
                                       "location_consent_at": datetime.now(timezone.utc).isoformat()}).eq("id", uid).execute()
    return {"ok": True}


def home_row(body: Home, zones: list[dict], outside_ok: bool = False) -> dict:
    """주소를 동, 약 100m 좌표, 같은 집 확인값으로 바꾼다. 주소 글자는 돌려주지 않는다."""
    res = geocode(body.address)
    if not res:
        raise HTTPException(422, "주소를 찾지 못했어요. 도로명이나 지번 주소로 다시 써 주세요.")
    z = zone_of(res["refined"]["structure"], zones) or {}
    if not z and not outside_ok:
        raise HTTPException(422, "숨길은 지금 대구 서구와 북구 하단만 지원해요.")
    point = res["result"]["point"]
    return {"home_zone_id": z.get("id"), "home_lat": round(float(point["y"]), 3), "home_lon": round(float(point["x"]), 3),
            "household_key": household_key(res["refined"]["text"], body.detail)}


@router.put("/me/home")
def set_home(body: Home, authorization: str | None = Header(None)):
    uid = current_user_id(authorization)
    zones = all_zones()
    row = {"id": uid, **home_row(body, zones, outside_ok=True)}  # 서비스 지역 밖이어도 저장한다. 그때는 동을 비운다
    get_db().table("profiles").upsert(row).execute()  # role은 넣지 않는다: 주민이 스스로 구청 담당자가 될 수 없게
    return {"home": home_out(row, zones)}


# ── 주소 찾기: 회원가입 화면에서 집 주소 후보를 보여 준다 ──
# 집 주소가 서버 접속 기록(URL)에 남지 않게 GET이 아닌 POST 본문으로 받는다. 받은 글자는 저장하지 않는다.
SEARCH_URL = "https://api.vworld.kr/req/search"
SEARCH_BBOX = "128.50,35.83,128.60,35.92"  # 서구·북구 하단 지도 범위(경도, 위도). 이 밖의 주소는 찾지 않는다


class AddressQuery(BaseModel):
    q: str = Field(min_length=2, max_length=60)


def short_addr(text: str) -> str:
    return re.sub(r"\s*\([^)]*\)$", "", text.replace("대구광역시", "대구")).strip()


@lru_cache(maxsize=512)  # 같은 글자를 다시 찾으면 브이월드를 부르지 않는다
def search_vworld(q: str, kind: str) -> tuple:
    try:
        r = requests.get(SEARCH_URL, timeout=10, params={
            "service": "search", "request": "search", "version": "2.0", "crs": "EPSG:4326", "size": 20, "page": 1,
            "query": q, "type": "address", "category": kind, "format": "json", "bbox": SEARCH_BBOX, "key": os.environ["VWORLD_KEY"]})
        res = r.json()["response"]
    except Exception:
        raise HTTPException(502, "주소 찾기 서비스에 연결하지 못했어요. 잠시 뒤 다시 해 주세요.") from None
    return tuple((i["address"].get("road") or "", i["address"].get("parcel") or "") for i in (res.get("result") or {}).get("items", []))


def in_service(road: str, parcel: str, zones: list[dict]) -> bool:
    text = f"{road} {parcel}"
    return any(f"대구광역시 {z['gu']}" in text and z["name"] in text for z in zones)


@router.post("/address/search")
def address_search(body: AddressQuery):
    q = re.sub(r"\s+", " ", body.q).strip()
    kind = "parcel" if re.search(r"(동|가)\s*\d", q) else "road"
    zones = all_zones()
    out, seen = [], set()
    for road, parcel in search_vworld(q, kind):
        full = road or parcel
        if not in_service(road, parcel, zones) or full in seen:
            continue
        seen.add(full)
        out.append({"address": short_addr(full), "road": short_addr(road) if road else "", "parcel": short_addr(parcel)})
        if len(out) == 5:
            break
    return {"items": out}


# ── 회원가입: 이메일 계정을 만들고 집 위치를 한 번에 저장한다 ──
class Signup(Home):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=72)
    agree_terms: bool        # 서비스 이용약관 (필수)
    agree_address: bool      # 주소 수집·이용 (필수)
    agree_alerts: bool = False  # 알림 수신 (선택)


@router.post("/signup")
def signup(body: Signup):
    email = body.email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "이메일 주소를 다시 확인해 주세요.")
    if not (body.agree_terms and body.agree_address):
        raise HTTPException(422, "필수 약관에 동의해 주세요.")
    row = home_row(body, all_zones())  # 주소가 서비스 지역이 아니면 계정을 만들기 전에 멈춘다
    row |= {"location_consent_version": CONSENT_VERSION, "location_consent_at": datetime.now(timezone.utc).isoformat()}  # 가입 때 받은 동의
    db = get_db()
    # shortcut: 메일 확인 단계 없이 바로 쓸 수 있게 만든다. 메일 인증을 넣으려면 email_confirm을 빼고 확인 메일을 보낸다.
    try:
        user = db.auth.admin.create_user({"email": email, "password": body.password, "email_confirm": True,
                                          "user_metadata": {"agree_alerts": body.agree_alerts}}).user
    except Exception as e:
        if "already" in str(e).lower() or getattr(e, "code", "") == "email_exists":
            raise HTTPException(409, "이미 가입한 이메일이에요. 로그인해 주세요.") from None
        raise HTTPException(502, "가입하지 못했어요. 잠시 뒤 다시 해 주세요.") from None
    try:
        db.table("profiles").upsert({"id": user.id, **row}).execute()
    except Exception:
        db.auth.admin.delete_user(user.id)  # 집을 못 저장하면 반쪽 계정을 남기지 않는다
        raise HTTPException(502, "가입하지 못했어요. 잠시 뒤 다시 해 주세요.") from None
    return {"ok": True}

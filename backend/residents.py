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
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import requests
from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, Field

from backend.db import get_db
from scripts.live_server import KST

router = APIRouter(prefix="/api")
CONSENT_VERSION = "2026-12-11"  # 위치정보 동의 약관 판. 화면(prototype/auth.js 의 VER)과 같아야 하고, 약관이 바뀌면 둘 다 올린다
HOME_LOCK = timedelta(days=30)  # 집 주소는 30일에 한 번만 바꾼다. 처음 넣은 주소는 세지 않는다
VWORLD_URL = "https://api.vworld.kr/req/address"


def current_user_id(authorization: str | None) -> str:
    token = (authorization or "").removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(401, "로그인이 필요해요.")
    for _ in range(2):  # Supabase 연결이 잠깐 끊긴 것이면 한 번 더 묻는다
        try:
            return get_db().auth.get_user(token).user.id
        except Exception as e:
            status = getattr(e, "status", 0)
            if 400 <= status < 500 and status != 429:  # Supabase 가 토큰을 거절했을 때만 만료다. 연결 오류·요청 몰림은 아니다
                raise HTTPException(401, "로그인이 만료됐어요. 다시 로그인해 주세요.") from None
    raise HTTPException(503, "로그인을 확인하지 못했어요. 잠시 뒤 다시 해 주세요.")


def zone_of(structure: dict, zones: list[dict]) -> dict | None:
    """브이월드 주소 구조에서 동을 찾는다. 예보 동은 행정동이라 행정동 코드(level4AC, 10자리)의 앞 8자리로 찾는다.
    도로명·지번 둘 다 이 값을 준다. 지도의 동 경계는 근사라서 집의 동은 좌표가 아니라 이 공식 코드로 정한다."""
    code = (structure.get("level4AC") or "")[:8]
    return next((z for z in zones if z["id"] == code), None)


def household_key(refined: str, detail: str = "") -> str:
    """같은 주소면 같은 값(동·호는 받지 않아 같은 건물은 같은 값). 주소를 되돌릴 수 없게 서버 비밀값으로 HMAC 한다.
    detail 은 이미 저장된 값과 같게 나오도록 빈 글자로 남겨 둔다."""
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
    address: str = Field(min_length=4, max_length=200)  # 도로명이나 지번 주소. 동·호·층은 받지 않는다(개인정보)


def home_out(row: dict | None, zones: list[dict]) -> dict | None:
    """서비스 지역(서구·북구 하단) 밖의 집이면 zone_id 등이 None 이고 in_service 가 False 다."""
    if not row or row.get("home_lat") is None:
        return None
    z = next((z for z in zones if z["id"] == row.get("home_zone_id")), {})
    return {"zone_id": z.get("id"), "zone_name": z.get("name"), "gu": z.get("gu"), "in_service": bool(z),
            "lat": row["home_lat"], "lon": row["home_lon"]}


def all_zones() -> list[dict]:
    """지금 예보 동(행정동)만. 옛 법정동 줄은 지난 기록 때문에 남아 있다(active = false)."""
    return get_db().table("zones").select("id, name, gu").eq("active", True).eq("service", True).execute().data  # 우리 집 동은 서비스 동만


@router.get("/config")
def config():
    """화면이 로그인할 때 쓰는 공개 값. 비밀 키는 넣지 않는다."""
    return {"supabaseUrl": os.environ["SUPABASE_URL"], "publishableKey": os.environ["SUPABASE_PUBLISHABLE_KEY"]}


@router.get("/me")
def me(authorization: str | None = Header(None)):
    uid = current_user_id(authorization)
    rows = get_db().table("profiles").select("role, home_zone_id, home_lat, home_lon, location_consent_version").eq("id", uid).execute().data
    row = rows[0] if rows else None
    # role: 관리자·구청 계정이 주민 화면으로 들어오면 화면이 로그아웃시키고 맞는 로그인 화면을 알려 준다
    return {"role": (row or {}).get("role", "resident"), "home": home_out(row, all_zones()),
            "consent_ok": bool(row) and row.get("location_consent_version") == CONSENT_VERSION}


@router.post("/me/consent")
def consent(authorization: str | None = Header(None)):
    """위치정보 수집·이용 동의(지금 약관 판)를 남긴다. 화면의 동의 창에서 "동의하고 계속"을 누르면 부른다."""
    uid = current_user_id(authorization)
    get_db().table("profiles").update({"location_consent_version": CONSENT_VERSION,
                                       "location_consent_at": datetime.now(timezone.utc).isoformat()}).eq("id", uid).execute()
    return {"ok": True}


def home_row(body: Home, zones: list[dict]) -> dict:
    """주소를 동, 약 100m 좌표, 같은 집 확인값으로 바꾼다. 주소 글자는 돌려주지 않는다.
    대구 주소만 받는다. 대구 안이면 예보 동 밖이어도 받고, 그때는 동을 비운다(서구·북구 하단 예보를 본다)."""
    res = geocode(body.address)
    if not res:
        raise HTTPException(422, "주소를 찾지 못했어요. 도로명이나 지번 주소로 다시 써 주세요.")
    structure = res["refined"]["structure"]
    if not (structure.get("level4AC") or "").startswith("27"):  # 행정동 코드 앞 두 자리 27 = 대구광역시
        raise HTTPException(422, "숨길은 대구 주소만 등록할 수 있어요.")
    z = zone_of(structure, zones) or {}
    point = res["result"]["point"]
    return {"home_zone_id": z.get("id"), "home_lat": round(float(point["y"]), 3), "home_lon": round(float(point["x"]), 3),
            "household_key": household_key(res["refined"]["text"])}


def home_locked_until(changed_at: str | None, now: datetime) -> datetime | None:
    """주소를 다시 바꿀 수 있는 때(한국 시간). 지금 바꿀 수 있으면 None."""
    at = changed_at and datetime.fromisoformat(changed_at) + HOME_LOCK
    return at.astimezone(KST) if at and at > now else None


@router.put("/me/home")
def set_home(body: Home, authorization: str | None = Header(None)):
    uid = current_user_id(authorization)
    zones = all_zones()
    row = {"id": uid, **home_row(body, zones)}
    old = get_db().table("profiles").select("home_lat, household_key, home_changed_at").eq("id", uid).execute().data
    if old and old[0]["home_lat"] is not None and old[0]["household_key"] != row["household_key"]:  # 처음 넣거나 같은 집이면 바꾼 것이 아니다
        now = datetime.now(timezone.utc)
        if at := home_locked_until(old[0]["home_changed_at"], now):
            raise HTTPException(409, f"주소는 30일에 한 번만 바꿀 수 있어요. {at:%Y-%m-%d %H:%M}부터 다시 바꿀 수 있어요.")
        row["home_changed_at"] = now.isoformat()
    get_db().table("profiles").upsert(row).execute()  # role은 넣지 않는다: 주민이 스스로 구청 담당자가 될 수 없게
    return {"home": home_out(row, zones)}


# ── 주소 찾기: 회원가입·우리 집 화면의 집 주소 후보, 첫 화면 "장소 또는 동네 검색"의 지도 위치 ──
# 집 주소가 서버 접속 기록(URL)에 남지 않게 GET이 아닌 POST 본문으로 받는다. 받은 글자는 저장하지 않는다.
# 대구 주소만 찾는다(집은 대구 주소만 저장한다). 도로명·지번 주소와 건물 이름(아파트·학교 등)을 함께 찾는다.
SEARCH_URL = "https://api.vworld.kr/req/search"


PER_MINUTE = 60  # 한 곳(IP)에서 1분에 부를 수 있는 횟수. 글자를 칠 때마다 찾아도 닿지 않고, 여럿이 같은 와이파이로 가입해도 되게 넉넉히 둔다
_calls: tuple[int, Counter] = (0, Counter())


def limit_calls(request: Request) -> None:
    """로그인 없이 브이월드를 부르는 주소를 누가 끝없이 부르지 못하게 막는다. IP 는 그 1분 동안만 메모리에 둔다.
    shortcut: 서버 하나 안에서만 센다. Vercel 이 서버를 여러 개 띄우면 그만큼 더 부를 수 있다. 모자라면 DB 나 Vercel 방화벽으로 센다."""
    global _calls
    minute = int(time.time() // 60)
    if _calls[0] != minute:
        _calls = (minute, Counter())
    ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "")
    _calls[1][ip] += 1
    if _calls[1][ip] > PER_MINUTE:
        raise HTTPException(429, "너무 자주 찾고 있어요. 1분 뒤에 다시 해 주세요.")


class AddressQuery(BaseModel):
    q: str = Field(min_length=2, max_length=60)


def short_addr(text: str) -> str:
    return re.sub(r"\s*\([^)]*\)$", "", text.replace("대구광역시", "대구")).strip()


@lru_cache(maxsize=512)  # 같은 글자를 다시 찾으면 브이월드를 부르지 않는다
def search_vworld(q: str, kind: str, category: str) -> tuple:
    """(도로명, 지번, 건물 이름, 위도, 경도) 묶음. kind 가 place 면 건물·장소 이름으로 찾는다."""
    params = {"service": "search", "request": "search", "version": "2.0", "crs": "EPSG:4326", "size": 10, "page": 1,
              "query": q, "type": kind, "format": "json", "key": os.environ["VWORLD_KEY"]}
    if category:
        params["category"] = category
    try:
        res = requests.get(SEARCH_URL, timeout=10, params=params).json()["response"]
    except Exception:
        raise HTTPException(502, "주소 찾기 서비스에 연결하지 못했어요. 잠시 뒤 다시 해 주세요.") from None
    def pt(i, k):  # 지도에서 그 자리로 가는 데 쓰는 좌표. 약 1m 단위로 줄인다
        try:
            return round(float(i["point"][k]), 5)
        except (KeyError, TypeError, ValueError):
            return None
    return tuple(((i.get("address") or {}).get("road") or "", (i.get("address") or {}).get("parcel") or "",
                  i.get("title") if kind == "place" else "", pt(i, "y"), pt(i, "x"))
                 for i in (res.get("result") or {}).get("items", []))


# 예보 동(행정동)에 든 법정동 이름. 주소 글자에는 법정동 이름이 나온다. 서구는 모든 법정동이 예보 동에 든다
SERVICE_LEGAL = {"서구": None, "북구": ("고성동", "침산동", "노원동", "노곡동", "매천동", "팔달동", "금호동", "사수동")}


def in_service(road: str, parcel: str) -> bool:
    """검색 결과에 붙이는 안내용 표시. 집 동은 가입할 때 공식 행정동 코드(zone_of)로 다시 정한다.
    shortcut: 침산동 가운데 예보 밖인 침산2동 주소도 '안'으로 보인다. 가입할 때 zone_of 가 걸러 낸다."""
    text = f"{road} {parcel}"
    return any(f"대구광역시 {gu}" in text and (names is None or any(n in text for n in names)) for gu, names in SERVICE_LEGAL.items())


def search_order(q: str) -> list[tuple[str, str]]:
    """번지처럼 보이면 지번부터, 아니면 도로명부터. 숫자가 없으면 건물 이름(아파트·학교 등)도 찾는다."""
    parcel_first = re.search(r"(동|가|리)\s*산?\s*\d", q)
    order = [("address", "parcel"), ("address", "road")] if parcel_first else [("address", "road"), ("address", "parcel")]
    return order + ([("place", "")] if not re.search(r"\d", q) or not parcel_first else [])


@router.post("/address/search")
def address_search(body: AddressQuery, request: Request):
    limit_calls(request)
    q = re.sub(r"\s+", " ", body.q).strip()
    q = q if q.startswith("대구") else f"대구 {q}"  # 브이월드는 전국에서 10건만 준다. 대구를 붙이지 않으면 대구 주소가 밀려난다
    out, seen = [], set()
    for kind, category in search_order(q):
        for road, parcel, title, lat, lon in search_vworld(q, kind, category):
            full = next((a for a in (road, parcel) if a.startswith("대구광역시")), None)  # 도로명에 도시 이름이 없을 때가 있다. 저장할 때 다른 도시로 찾지 않게 있는 쪽을 쓴다
            if not full or full in seen:
                continue
            seen.add(full)
            out.append({"address": full, "road": short_addr(road) if road else "", "parcel": short_addr(parcel),
                        "name": title or "", "in_service": in_service(road, parcel), "lat": lat, "lon": lon})
        if len(out) >= 8:
            break
    return {"items": out[:8]}


# ── 회원가입: 이메일 계정을 만들고 집 위치를 한 번에 저장한다 ──
PW_RULE = "비밀번호는 영문과 숫자를 섞어 8자 이상, 띄어쓰기 없이 정해 주세요."


def pw_ok(pw: str) -> bool:
    """비밀번호 규칙(화면 login.html 의 pwProblem 과 같다): 8~72자, 영문·숫자 모두, 띄어쓰기 없음."""
    return 8 <= len(pw) <= 72 and bool(re.search(r"[A-Za-z]", pw)) and bool(re.search(r"\d", pw)) and not re.search(r"\s", pw)


class Signup(Home):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=72)
    agree_terms: bool        # 서비스 이용약관 (필수)
    agree_address: bool      # 주소 수집·이용 (필수)
    agree_alerts: bool = False  # 알림 수신 (선택)


@router.post("/signup")
def signup(body: Signup, request: Request):
    limit_calls(request)
    email = body.email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "이메일 주소를 다시 확인해 주세요.")
    if not pw_ok(body.password):
        raise HTTPException(422, PW_RULE)
    if not (body.agree_terms and body.agree_address):
        raise HTTPException(422, "필수 약관에 동의해 주세요.")
    row = home_row(body, all_zones())
    row |= {"location_consent_version": CONSENT_VERSION, "location_consent_at": datetime.now(timezone.utc).isoformat()}  # 가입 때 받은 동의
    db = get_db()
    # 메일 인증: 확인 메일의 링크를 눌러야 로그인된다(메일은 화면이 Supabase 로 보낸다). Supabase 에 메일 서버(SMTP)를 넣기 전에
    # 켜면 메일이 가지 않아 아무도 가입하지 못하므로, 넣은 뒤 환경 변수 SIGNUP_MAIL_CONFIRM=1 로 켠다
    confirm = os.getenv("SIGNUP_MAIL_CONFIRM") == "1"
    try:
        user = db.auth.admin.create_user({"email": email, "password": body.password, "email_confirm": not confirm,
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
    return {"ok": True, "confirm": confirm}

"""숨길 관리자(admin) 계정: 주민 제보를 받아 처리하는 운영자. 구청 담당자(officers.py)와 다르다.

- 계정은 scripts/create_admin.py 로 만든다. profiles.role 이 'admin' 인 계정만 통과한다.
- 제보 내용(메모 등)처럼 관리자만 볼 자료를 주는 API는 current_admin_id 로 막는다.
"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field

from backend.db import get_db
from backend.officers import OFFICER_DOMAIN
from backend.residents import current_user_id

router = APIRouter(prefix="/api/admin")
NEED_ADMIN = "숨길 관리자 권한이 필요해요. 관리자 계정으로 로그인해 주세요."


def current_admin_id(authorization: str | None) -> str:
    uid = current_user_id(authorization)
    rows = get_db().table("profiles").select("role").eq("id", uid).execute().data
    if not rows or rows[0]["role"] != "admin":
        raise HTTPException(403, NEED_ADMIN)
    return uid


@router.get("/me")
def me(authorization: str | None = Header(None)):
    current_admin_id(authorization)
    return {"ok": True}


# ---------- 구청 리포트 이용 기록 (admin-usage.html) ----------
@router.get("/usage")
def usage(days: int = Query(28, ge=1, le=180), authorization: str | None = Header(None)):
    """구청 담당자가 리포트를 만들고(make) 복사하고(copy) 주간 리포트를 연(weekly) 기록. 새것부터."""
    current_admin_id(authorization)
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    rows = (get_db().table("report_usage").select("kind,created_at,officers(department)")
            .gte("created_at", since).order("created_at", desc=True).limit(1000).execute().data)
    return {"usage": [{"kind": r["kind"], "at": r["created_at"], "department": (r.get("officers") or {}).get("department")} for r in rows]}


# ---------- 구청 담당자 계정 (admin-service.html) ----------
class NewOfficer(BaseModel):
    login_id: str = Field(pattern=r"^[a-z0-9_]{3,30}$")
    password: str = Field(min_length=10, max_length=72)
    name: str | None = Field(None, max_length=20)
    department: str | None = Field(None, max_length=30)


class OfficerActive(BaseModel):
    login_id: str = Field(pattern=r"^[a-z0-9_]{3,30}$")
    active: bool


class OfficerPassword(BaseModel):
    login_id: str = Field(pattern=r"^[a-z0-9_]{3,30}$")
    password: str = Field(min_length=10, max_length=72)


@router.get("/officers")
def officers(authorization: str | None = Header(None)):
    current_admin_id(authorization)
    rows = get_db().table("officers").select("login_id,name,department,active,created_at").order("created_at").execute().data
    return {"officers": rows}


@router.post("/officers")
def create_officer(body: NewOfficer, authorization: str | None = Header(None)):
    """구청 담당자 계정 만들기(scripts/create_officer.py 와 같은 일). 비밀번호는 저장하거나 돌려주지 않는다."""
    current_admin_id(authorization)
    db = get_db()
    if db.table("officers").select("id").eq("login_id", body.login_id).execute().data:
        raise HTTPException(409, "이미 있는 아이디예요. 다른 아이디를 써 주세요.")
    try:
        user = db.auth.admin.create_user({"email": f"{body.login_id}@{OFFICER_DOMAIN}", "password": body.password,
                                          "email_confirm": True}).user
    except Exception:
        raise HTTPException(400, "계정을 만들지 못했어요. 비밀번호를 더 길게 하거나 다른 아이디를 써 주세요.")
    try:
        db.table("profiles").upsert({"id": user.id, "role": "officer"}).execute()
        db.table("officers").insert({"id": user.id, "login_id": body.login_id, "name": (body.name or "").strip() or None,
                                     "department": (body.department or "").strip() or None}).execute()
    except Exception:
        db.auth.admin.delete_user(user.id)  # 명단에 없는 반쪽 계정이 남지 않게
        raise HTTPException(500, "계정을 만들지 못했어요. 잠시 뒤 다시 해 주세요.")
    return {"login_id": body.login_id}


@router.post("/officers/active")
def set_active(body: OfficerActive, authorization: str | None = Header(None)):
    """사용 중지(지우지 않는다)와 다시 사용. 막으면 다음 요청부터 구청 화면과 API를 못 쓴다."""
    current_admin_id(authorization)
    rows = get_db().table("officers").update({"active": body.active}).eq("login_id", body.login_id).execute().data
    if not rows:
        raise HTTPException(404, "없는 아이디예요.")
    return {"login_id": body.login_id, "active": body.active}


@router.post("/officers/password")
def set_password(body: OfficerPassword, authorization: str | None = Header(None)):
    """담당자가 비밀번호를 잊었을 때 관리자가 다시 정한다. 관리자는 바꾸기 전에 구청 대표 번호로 본인인지 확인한다.
    바꾸면 Supabase 가 그 담당자의 로그인을 모든 기기에서 끊는다. 비밀번호는 저장하거나 돌려주지 않는다."""
    current_admin_id(authorization)
    db = get_db()
    rows = db.table("officers").select("id,active").eq("login_id", body.login_id).execute().data
    if not rows:
        raise HTTPException(404, "없는 아이디예요.")
    if not rows[0]["active"]:
        raise HTTPException(409, "사용 중지된 계정이에요. 다시 사용으로 바꾼 뒤 비밀번호를 정해 주세요.")
    try:
        db.auth.admin.update_user_by_id(rows[0]["id"], {"password": body.password})
    except Exception:
        raise HTTPException(400, "비밀번호를 바꾸지 못했어요. 더 길게 하거나 잠시 뒤 다시 해 주세요.") from None
    return {"ok": True}

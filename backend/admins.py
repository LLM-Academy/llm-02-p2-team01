"""숨길 관리자(admin) 계정: 주민 제보를 받아 처리하는 운영자. 구청 담당자(officers.py)와 다르다.

- 계정은 scripts/create_admin.py 로 만든다. profiles.role 이 'admin' 인 계정만 통과한다.
- 제보 내용(메모 등)처럼 관리자만 볼 자료를 주는 API는 current_admin_id 로 막는다.
"""
from fastapi import APIRouter, Header, HTTPException

from backend.db import get_db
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

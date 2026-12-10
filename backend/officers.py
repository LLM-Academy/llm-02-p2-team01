"""구청 담당자 계정: 아이디·비밀번호 로그인(Supabase Auth)과 담당자 확인.

- 계정은 관리자가 scripts/create_officer.py 로 만든다. 스스로 가입하는 길은 없다.
- 아이디는 Supabase Auth의 이메일 칸에 "아이디@OFFICER_DOMAIN"으로 넣는다. 메일은 보내지 않는다.
- 의심 구역, 사업장 이력처럼 담당자만 볼 자료를 주는 API는 current_officer_id 로 막는다.
"""
from fastapi import APIRouter, Header, HTTPException

from backend.db import get_db
from backend.residents import current_user_id

router = APIRouter(prefix="/api/officer")
OFFICER_DOMAIN = "officer.sumgil.local"  # 화면(admin-login.html)의 값과 같아야 한다


def current_officer_id(authorization: str | None) -> str:
    uid = current_user_id(authorization)
    rows = get_db().table("profiles").select("role").eq("id", uid).execute().data
    if not rows or rows[0]["role"] != "officer":
        raise HTTPException(403, "구청 담당자 계정이 아니에요.")
    return uid


@router.get("/me")
def me(authorization: str | None = Header(None)):
    current_officer_id(authorization)
    return {"role": "officer"}

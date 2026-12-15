"""구청 담당자 계정: 아이디·비밀번호 로그인(Supabase Auth)과 담당자 확인.

- 계정은 관리자가 scripts/create_officer.py 로 만든다. 스스로 가입하는 길은 없다.
- 아이디는 Supabase Auth의 이메일 칸에 "아이디@OFFICER_DOMAIN"으로 넣는다. 메일은 보내지 않는다.
- 담당자 명단은 officers 표다. 사용 중지(active=false)하면 다음 요청부터 막힌다(scripts/manage_officers.py).
- 의심 구역, 사업장 이력처럼 담당자만 볼 자료를 주는 API는 current_officer_id 로 막는다.
"""
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from backend.db import get_db
from backend.residents import current_user_id

router = APIRouter(prefix="/api/officer")
OFFICER_DOMAIN = "officer.sumgil.local"  # 화면(admin-login.html)의 값과 같아야 한다
NEED_OFFICER = "구청 담당자 권한이 필요한 화면이에요. 담당자 계정으로 로그인해 주세요."


def current_officer_id(authorization: str | None) -> str:
    uid = current_user_id(authorization)
    rows = get_db().table("officers").select("active").eq("id", uid).execute().data
    if not rows:
        raise HTTPException(403, NEED_OFFICER)
    if not rows[0]["active"]:
        raise HTTPException(403, "사용이 중지된 담당자 계정이에요. 관리자에게 문의해 주세요.")
    return uid


@router.get("/me")
def me(authorization: str | None = Header(None)):
    current_officer_id(authorization)
    return {"role": "officer"}


SUSPECTS = Path(__file__).with_name("suspects.json")


@router.get("/suspects")
def suspects(authorization: str | None = Header(None)):
    """의심 후보마다 동 냄새에 보탠 몫(scripts/export_suspects.py). 담당자에게만 준다."""
    current_officer_id(authorization)
    return FileResponse(SUSPECTS, media_type="application/json")


class Usage(BaseModel):
    kind: Literal["make", "copy", "weekly"]


@router.post("/usage")
def usage(body: Usage, authorization: str | None = Header(None)):
    """리포트를 쓴 기록 하나(리포트 작성, 글 복사, 주간 리포트 열람). 숨길 관리자 화면이 센다."""
    oid = current_officer_id(authorization)
    get_db().table("report_usage").insert({"officer_id": oid, "kind": body.kind}).execute()
    return {"ok": True}

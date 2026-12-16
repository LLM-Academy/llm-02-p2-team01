"""구청 담당자 계정: 아이디·비밀번호 로그인(Supabase Auth)과 담당자 확인.

- 계정은 관리자가 scripts/create_officer.py 로 만든다. 스스로 가입하는 길은 없다.
- 아이디는 Supabase Auth의 이메일 칸에 "아이디@OFFICER_DOMAIN"으로 넣는다. 메일은 보내지 않는다.
- 담당자 명단은 officers 표다. 사용 중지(active=false)하면 다음 요청부터 막힌다(scripts/manage_officers.py).
- 의심 구역, 사업장 이력처럼 담당자만 볼 자료를 주는 API는 current_officer_id 로 막는다.
"""
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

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


# ---- 시뮬레이션 기록: 구청 화면 「시뮬레이션」의 「저장하기」(screens/public-sim.html snapshot()).
#      화면이 계산한 값을 그대로 남기는 기록이라, 크기와 범위만 막는다. 사업장 이름은 없다(배출원은 종류와 동 이름).
Pct = Field(ge=0, le=1000)


class SimWind(BaseModel):
    mode: Literal["fixed", "fcst"]
    dir: int | None = Field(None, ge=0, lt=360)
    speed: float | None = Field(None, ge=0, le=60)


class SimHours(BaseModel):  # 조업 시간
    s: int = Field(ge=0, le=23)
    e: int = Field(ge=1, le=24)


class SimSite(SimHours):
    label: str = Field(max_length=60)
    on: float = Pct
    off: float = Pct


class SimAdd(SimHours):  # 새로 놓아 본 배출원(지도 좌표 m, 천 OU·m³/분)
    x: float
    y: float
    emit: float = Field(ge=0, le=1e6)
    dong: str = Field(max_length=20)


class SimHour(BaseModel):
    hour: int = Field(ge=0, le=23)
    dir: int = Field(ge=0, lt=360)
    speed: float = Field(ge=0, le=60)


Levels = list[Annotated[int, Field(ge=1, le=5)]]


class SimZone(BaseModel):
    id: str = Field(max_length=20)
    name: str = Field(max_length=20)
    before: Levels = Field(max_length=48)
    after: Levels = Field(max_length=48)


class SimRun(BaseModel):
    wind: SimWind
    sites: list[SimSite] = Field(max_length=20)
    adds: list[SimAdd] = Field(max_length=5)
    hours: list[SimHour] = Field(min_length=1, max_length=48)
    zones: list[SimZone] = Field(min_length=1, max_length=60)


@router.post("/sims")
def save_sim(body: SimRun, authorization: str | None = Header(None)):
    """시뮬레이션 하나를 기록에 남긴다. 리포트가 나중에 읽어 쓴다."""
    oid = current_officer_id(authorization)
    d = body.model_dump()
    row = get_db().table("sim_runs").insert({
        "officer_id": oid, "wind": d["wind"],
        "scenario": {"sites": d["sites"], "adds": d["adds"]},
        "result": {"hours": d["hours"], "zones": d["zones"]},
    }).execute().data[0]
    return {"ok": True, "id": row["id"]}


@router.get("/sims")
def list_sims(authorization: str | None = Header(None)):
    """시뮬레이션 기록 화면(screens/public-sims.html)이 읽는다. 최근 50개, 새것부터. 누가 저장했는지는 보내지 않는다."""
    current_officer_id(authorization)
    rows = get_db().table("sim_runs").select("id,wind,scenario,result,created_at").order("created_at", desc=True).limit(50).execute().data
    return {"runs": rows}


class SimIds(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=50)


@router.post("/sims/delete")
def delete_sims(body: SimIds, authorization: str | None = Header(None)):
    """시뮬레이션 기록 화면에서 고른 기록을 지운다. 기록은 담당자가 같이 쓰므로 누가 저장했든 지울 수 있다."""
    current_officer_id(authorization)
    get_db().table("sim_runs").delete().in_("id", body.ids).execute()
    return {"ok": True}

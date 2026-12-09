"""숨길 서버. Vercel은 pyproject.toml의 entrypoint로 이 파일의 app을 연다.

내 컴퓨터에서 실행: python -X utf8 -m uvicorn backend.server:app --reload  → http://localhost:8000
"""
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Response

from backend.db import get_db
from backend.residents import router as residents
from scripts import live_server as wind

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

app = FastAPI(title="숨길")
app.include_router(residents)


@app.get("/wind.json")
def wind_json(response: Response):
    now = datetime.now(wind.KST)
    with wind._lock:
        data = wind.build(now, wind.cached("현재 바람", wind.fetch_now, now), wind.cached("예보", wind.fetch_fcst, now))
    # 서버가 여러 개 떠도 기상청을 자주 부르지 않게 Vercel이 1분 동안 같은 답을 준다
    response.headers["Cache-Control"] = "public, max-age=0, s-maxage=60"
    return data


@app.get("/api/zones")
def zones():
    return get_db().table("zones").select("id, name, gu").order("id").execute().data


app.frontend("/", directory=ROOT / "prototype")

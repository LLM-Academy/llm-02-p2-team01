"""숨길 서버. Vercel은 pyproject.toml의 entrypoint로 이 파일의 app을 연다.

내 컴퓨터에서 실행: python -X utf8 -m uvicorn backend.server:app --reload  → http://localhost:8000
"""
import mimetypes
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.admins import router as admins
from backend.alerts import router as alerts
from backend.coach import router as coach
from backend.db import get_db
from backend.forecast import router as forecast
from backend.odor_reports import router as odor_reports
from backend.officers import router as officers
from backend.points import router as points
from backend.report import router as report
from backend.residents import router as residents
from backend.verify import router as verify
from scripts import live_server as wind

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
mimetypes.add_type("application/vnd.android.package-archive", ".apk")  # 서버 컴퓨터에 따라 .apk 종류를 몰라서 글자 파일로 보낸다

app = FastAPI(title="숨길")


@app.middleware("http")
async def no_cache_screens(request: Request, call_next):
    """화면 파일(html·js·css·자료)은 브라우저가 쓰기 전에 바뀌었는지 서버에 묻게 한다(no-cache). 바뀌지 않았으면 304 라 다시 받지 않는다.
    이게 없으면 배포 뒤에도 브라우저가 예전 js 를 써서 화면이 어긋났다. API 와 따로 정한 응답(Cache-Control 이 이미 있는 것)은 건드리지 않는다."""
    response = await call_next(request)
    if not request.url.path.startswith("/api/") and "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "no-cache"
    return response
app.include_router(residents)
app.include_router(officers)
app.include_router(odor_reports)
app.include_router(admins)
app.include_router(alerts)
app.include_router(points)
for agent in (forecast, report, coach, verify):  # AI 에이전트 (docs/07_에이전트_설계.md)
    app.include_router(agent)


@app.get("/wind.json")
def wind_json(response: Response):
    data = wind.latest(datetime.now(wind.KST))  # 실측과 예보를 동시에 받는다
    # 서버가 여러 개 떠도 기상청을 자주 부르지 않게 Vercel이 1분 동안 같은 답을 준다
    response.headers["Cache-Control"] = "public, max-age=0, s-maxage=60"
    return data


@app.get("/api/zones")
def zones():
    return get_db().table("zones").select("id, name, gu, service").eq("active", True).order("id").execute().data  # 옛 법정동 줄은 빼고. service=false 는 예보 보기만 하는 이웃 동


@app.get("/app")
def app_download():
    """앱 내려받기 화면의 짧은 주소. 설치 파일은 prototype/soomgil.apk → /soomgil.apk"""
    return FileResponse(ROOT / "prototype" / "screens" / "app.html")


app.mount("/brand", StaticFiles(directory=ROOT / "brand"))  # 로고·캐릭터는 brand/ 한 곳에만 둔다
app.frontend("/", directory=ROOT / "prototype")

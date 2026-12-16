"""주민 악취 알림: 설정 저장, 브라우저 웹 푸시, 안드로이드 앱 알림(Firebase), 카카오톡 "나에게 보내기", 1시간마다 보낼 알림 고르기.

- 알림은 AI 없이 코드가 예보(latest_forecasts)와 설정만 보고 정한다. 문구에 수치를 만들지 않고 예보 단계만 옮긴다.
- 장소는 동 코드만 받는다. 주소, 좌표, 건강 정보는 받지 않는다.
- 웹 푸시 키(VAPID)는 scripts/make_vapid.py 가 .env 에 만든다. 카카오는 카카오로 로그인한 계정만, 그 사람의 카카오톡으로만 보낸다.
- 카카오 토큰은 서버 비밀값으로 암호화해 저장하고 로그에 남기지 않는다.
"""
import base64
import hashlib
import hmac
import json
import os
import time
from datetime import datetime, timedelta
from typing import Literal

import requests
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field, model_validator

from backend.db import get_db, pages
from backend.residents import current_user_id
from scripts.live_server import KST

router = APIRouter(prefix="/api")
SITE = os.getenv("SITE_URL", "https://soomgil-daegu.vercel.app")
WORD = ["냄새 거의 없음", "냄새 거의 없음", "약함", "보통", "짙음", "매우 짙음"]  # 화면(resident.js WORD)과 같다
AGAIN = timedelta(hours=3)  # 같은 동·같은 종류 알림은 3시간 안에 다시 보내지 않는다


# ── 설정: 화면(prototype/alerts.js)의 AL 모양 그대로 저장한다 ──
class AlertPlace(BaseModel):
    id: str = Field(pattern=r"^p\d{1,15}$")
    name: str = Field(min_length=1, max_length=20)
    icon: Literal["school", "work", "house", "pin"]
    zone: str = Field(pattern=r"^\d{8}$")
    time: Literal["always", "day", "night", "custom"]
    from_h: int | None = Field(None, ge=0, le=23)  # custom 일 때만: from_h시부터 to_h시 전까지. 끝이 작으면 밤을 넘는다
    to_h: int | None = Field(None, ge=0, le=23)
    on: bool

    @model_validator(mode="after")
    def custom_hours(self):
        if self.time != "custom":
            self.from_h = self.to_h = None
        elif self.from_h is None or self.to_h is None or self.from_h == self.to_h:
            raise ValueError("시작과 끝 시각을 서로 다르게 골라 주세요.")
        return self


class AlertWhat(BaseModel):
    before: bool
    clear: bool
    daily: bool
    neigh: bool


class AlertSettings(BaseModel):
    on: bool
    places: list[AlertPlace] = Field(max_length=3)  # 우리 집 + 3곳. 우리 집은 계정의 집을 따라가서 저장하지 않는다
    lv: Literal[1, 2, 3, 4, 5]
    what: AlertWhat
    lead: Literal[30, 60, 120]
    how: Literal["browser", "kakao"] = "browser"  # 예전 화면은 둘 중 하나를 골랐다. 지금은 기기 알림이 기본이고 카카오톡은 kakao 로 더한다
    kakao: bool | None = None  # 카카오톡으로도 받기. 없으면 예전 값(how)을 따른다
    quiet: bool = False  # 없앤 '야간 방해 금지'. 예전 화면과 저장된 설정에 남아 있어 받기만 하고 쓰지 않는다
    max: Literal[0, 3, 5]

    @model_validator(mode="after")
    def old_how(self):
        if self.kakao is None:
            self.kakao = self.how == "kakao"
        return self


def wants_kakao(st: dict) -> bool:
    """카카오톡으로도 받는지. kakao 가 없는 예전 설정은 how 로 본다."""
    k = st.get("kakao")
    return st.get("how") == "kakao" if k is None else k


@router.get("/me/alerts")
def get_alerts(authorization: str | None = Header(None)):
    """저장한 알림 설정과 받을 곳 연결 상태. 설정이 없으면 settings 가 None 이라 화면이 기본값을 쓴다."""
    uid, db = current_user_id(authorization), get_db()
    rows = db.table("alert_settings").select("settings").eq("user_id", uid).execute().data
    push = db.table("push_subscriptions").select("id", count="exact").eq("user_id", uid).execute().count or 0
    kakao = bool(db.table("kakao_tokens").select("user_id").eq("user_id", uid).execute().data)
    return {"settings": rows[0]["settings"] if rows else None, "push_devices": push, "kakao": kakao}


@router.put("/me/alerts")
def put_alerts(body: AlertSettings, authorization: str | None = Header(None)):
    uid = current_user_id(authorization)
    body.what.before = True  # 미리 알림은 끌 수 없다
    get_db().table("alert_settings").upsert({"user_id": uid, "settings": body.model_dump(),
                                             "updated_at": datetime.now(KST).isoformat()}).execute()
    return {"ok": True}


# ── 브라우저 웹 푸시 ──
class PushKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class PushSub(BaseModel):
    endpoint: str = Field(pattern=r"^https://", max_length=1000)
    keys: PushKeys


@router.get("/push/key")
def push_key():
    """브라우저가 구독할 때 쓰는 공개 키(VAPID). 비밀 키는 서버에만 있다."""
    key = os.getenv("VAPID_PUBLIC_KEY")
    if not key:
        raise HTTPException(503, "알림 서버가 아직 준비되지 않았어요.")
    return {"key": key}


@router.post("/me/push")
def push_subscribe(body: PushSub, authorization: str | None = Header(None)):
    """이 기기(브라우저)를 알림 받을 곳으로 등록한다. 같은 기기는 한 줄만 남는다."""
    uid = current_user_id(authorization)
    get_db().table("push_subscriptions").upsert({"user_id": uid, "endpoint": body.endpoint, "p256dh": body.keys.p256dh,
                                                 "auth": body.keys.auth}, on_conflict="endpoint").execute()
    return {"ok": True}


# ── 안드로이드 앱 알림 (Firebase 클라우드 메시징, FCM) ──
# 앱 기기도 push_subscriptions 에 "fcm:기기 토큰"으로 함께 담는다. 웹 푸시 주소는 늘 https:// 라 겹치지 않는다.
FCM = "fcm:"


class AppPush(BaseModel):
    token: str = Field(min_length=20, max_length=900, pattern=r"^[\w:-]+$")


@router.post("/me/push/app")
def push_app(body: AppPush, authorization: str | None = Header(None)):
    """안드로이드 앱(mobile/)이 깔린 이 기기를 알림 받을 곳으로 등록한다."""
    uid = current_user_id(authorization)
    get_db().table("push_subscriptions").upsert({"user_id": uid, "endpoint": FCM + body.token, "p256dh": "", "auth": ""},
                                                on_conflict="endpoint").execute()
    return {"ok": True}


def _fcm_account() -> dict:
    """Firebase 서비스 계정 키. JSON 그대로 또는 base64 로 바꾼 글."""
    raw = os.environ["FCM_SERVICE_ACCOUNT"].strip()
    return json.loads(raw if raw.startswith("{") else base64.b64decode(raw))


_fcm_access = {"value": None, "until": 0.0}


def fcm_access(acc: dict) -> str:
    """서비스 계정 키로 서명해 구글에서 1시간짜리 접근 토큰을 받는다."""
    now = int(time.time())
    if _fcm_access["value"] and now < _fcm_access["until"]:
        return _fcm_access["value"]
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
    url = "https://oauth2.googleapis.com/token"
    msg = b64(b'{"alg":"RS256","typ":"JWT"}') + "." + b64(json.dumps(
        {"iss": acc["client_email"], "scope": "https://www.googleapis.com/auth/firebase.messaging", "aud": url, "iat": now, "exp": now + 3600}).encode())
    sig = serialization.load_pem_private_key(acc["private_key"].encode(), None).sign(msg.encode(), padding.PKCS1v15(), hashes.SHA256())
    r = requests.post(url, timeout=10, data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": f"{msg}.{b64(sig)}"})
    r.raise_for_status()
    _fcm_access.update(value=r.json()["access_token"], until=now + 3300)
    return _fcm_access["value"]


def fcm_send(db, endpoint: str, title: str, body: str) -> bool:
    """앱 한 대에 보낸다. 앱을 지웠으면(404) 그 줄을 지운다."""
    try:
        acc = _fcm_account()
        r = requests.post(f"https://fcm.googleapis.com/v1/projects/{acc['project_id']}/messages:send", timeout=10,
                          headers={"Authorization": f"Bearer {fcm_access(acc)}"},
                          json={"message": {"token": endpoint.removeprefix(FCM), "notification": {"title": title, "body": body},
                                            "android": {"priority": "high", "ttl": "10800s", "notification": {"channel_id": "soomgil_alerts"}}}})
        if r.status_code == 404:
            db.table("push_subscriptions").delete().eq("endpoint", endpoint).execute()
        return r.ok
    except Exception:
        return False


def push_send(db, sub: dict, title: str, body: str) -> bool:
    """한 기기에 보낸다. 브라우저가 구독을 끊었으면(404·410) 그 줄을 지운다."""
    if sub["endpoint"].startswith(FCM):
        return fcm_send(db, sub["endpoint"], title, body)
    from pywebpush import WebPushException, webpush
    try:
        webpush({"endpoint": sub["endpoint"], "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}},
                json.dumps({"title": title, "body": body, "url": "/"}, ensure_ascii=False),
                vapid_private_key=os.environ["VAPID_PRIVATE_KEY"], vapid_claims={"sub": SITE}, timeout=10)
        return True
    except WebPushException as e:
        if e.response is not None and e.response.status_code in (404, 410):
            db.table("push_subscriptions").delete().eq("endpoint", sub["endpoint"]).execute()
        return False
    except Exception:
        return False


# ── 카카오톡 나에게 보내기 ──
KAKAO_SEND = "https://kapi.kakao.com/v2/api/talk/memo/default/send"
KAKAO_TOKEN = "https://kauth.kakao.com/oauth/token"


def _box():
    from cryptography.fernet import Fernet
    key = hmac.new(os.environ["HOUSEHOLD_SECRET"].encode(), b"kakao-token", hashlib.sha256).digest()
    return Fernet(base64.urlsafe_b64encode(key))


class KakaoTokens(BaseModel):
    access_token: str = Field(min_length=10, max_length=500)
    refresh_token: str | None = Field(default=None, max_length=500)


@router.post("/me/kakao")
def kakao_connect(body: KakaoTokens, authorization: str | None = Header(None)):
    """카카오 로그인(talk_message 동의)에서 받은 토큰을 저장한다. 토큰이 진짜인지 카카오에 한 번 묻는다."""
    uid = current_user_id(authorization)
    try:
        ok = requests.get("https://kapi.kakao.com/v1/user/access_token_info", timeout=10,
                          headers={"Authorization": f"Bearer {body.access_token}"}).ok
    except Exception:
        raise HTTPException(502, "카카오에 연결하지 못했어요. 잠시 뒤 다시 해 주세요.") from None
    if not ok:
        raise HTTPException(400, "카카오 연결이 만료됐어요. 다시 연결해 주세요.")
    secret = _box().encrypt(json.dumps({"a": body.access_token, "r": body.refresh_token}).encode()).decode()
    get_db().table("kakao_tokens").upsert({"user_id": uid, "token": secret, "updated_at": datetime.now(KST).isoformat()}).execute()
    return {"ok": True}


@router.delete("/me/kakao")
def kakao_disconnect(authorization: str | None = Header(None)):
    uid = current_user_id(authorization)
    get_db().table("kakao_tokens").delete().eq("user_id", uid).execute()
    return {"ok": True}


def _kakao_post(access: str, text: str) -> requests.Response:
    tpl = {"object_type": "text", "text": text[:200], "link": {"web_url": SITE, "mobile_web_url": SITE}, "button_title": "예보 보기"}
    return requests.post(KAKAO_SEND, timeout=10, headers={"Authorization": f"Bearer {access}"},
                         data={"template_object": json.dumps(tpl, ensure_ascii=False)})


def kakao_send(db, row: dict, text: str) -> bool:
    """만료된 토큰은 refresh 토큰으로 한 번 새로 받고 다시 보낸다."""
    try:
        box = _box()
        tok = json.loads(box.decrypt(row["token"].encode()))
        r = _kakao_post(tok["a"], text)
        if r.status_code == 401 and tok.get("r") and os.getenv("KAKAO_REST_API_KEY"):
            data = {"grant_type": "refresh_token", "client_id": os.environ["KAKAO_REST_API_KEY"], "refresh_token": tok["r"]}
            if os.getenv("KAKAO_CLIENT_SECRET"):
                data["client_secret"] = os.environ["KAKAO_CLIENT_SECRET"]
            new = requests.post(KAKAO_TOKEN, data=data, timeout=10).json()
            if not new.get("access_token"):
                return False
            tok = {"a": new["access_token"], "r": new.get("refresh_token") or tok["r"]}
            db.table("kakao_tokens").update({"token": box.encrypt(json.dumps(tok).encode()).decode(),
                                             "updated_at": datetime.now(KST).isoformat()}).eq("user_id", row["user_id"]).execute()
            r = _kakao_post(tok["a"], text)
        return r.ok
    except Exception:
        return False


TITLE = "숨길 · 악취 알림"


def deliver(db, uid: str, kakao: bool, text: str) -> list[str]:
    """등록한 기기(브라우저·앱)에 보내고, kakao 면 카카오톡으로도 보낸다. 닿은 곳을 돌려준다(없으면 빈 목록)."""
    subs = db.table("push_subscriptions").select("endpoint,p256dh,auth").eq("user_id", uid).execute().data
    out = ["push"] if sum(push_send(db, s, TITLE, text) for s in subs) else []
    if kakao:
        rows = db.table("kakao_tokens").select("user_id,token").eq("user_id", uid).execute().data
        if rows and kakao_send(db, rows[0], text):
            out.append("kakao")
    return out


def demo_text(name: str, rows: list[dict]) -> str:
    """시연 알림 글. 우리 동네 실제 예보 가운데 앞으로 6시간에서 가장 짙은 때를 옮긴다. rows: [{t(KST), risk}] 시각순."""
    if not rows:
        return "[시연] 알림은 이렇게 와요. 실제 알림은 예보가 고른 단계를 넘을 때 보내 드려요."
    top = max(rows, key=lambda r: r["risk"])
    if top["risk"] == 1:
        return f"[시연 · {name}] 앞으로 6시간은 냄새가 거의 없을 것으로 예측돼요. 환기하기 좋아요."
    tail = "창문을 미리 닫아 두세요." if top["risk"] >= 3 else "냄새가 느껴지면 창문을 닫아 주세요."
    return f"[시연 · {name}] {top['t'].hour}시쯤 {top['risk']}단계 {WORD[top['risk']]}으로 예측돼요. {tail}"


@router.post("/me/alerts/test")
def alerts_test(authorization: str | None = Header(None)):
    """시연 알림: 우리 집 동의 실제 예보로 알림을 지금 한 번 보낸다. sent 는 닿은 곳(push·kakao)이고, 비어 있으면 화면이 이 기기에 직접 띄운다."""
    uid, db, now = current_user_id(authorization), get_db(), datetime.now(KST)
    rows = db.table("alert_settings").select("settings").eq("user_id", uid).execute().data
    home = db.table("profiles").select("home_zone_id").eq("id", uid).execute().data
    zone, name, fc = home[0]["home_zone_id"] if home else None, "", []
    if zone:
        name = db.table("zones").select("name").eq("id", zone).execute().data[0]["name"]
        fc = [{"t": datetime.fromisoformat(r["target_at"]).astimezone(KST), "risk": r["risk"]} for r in
              db.table("latest_forecasts").select("target_at,risk").eq("zone_id", zone)
              .gte("target_at", now.replace(minute=0, second=0, microsecond=0).isoformat())
              .lte("target_at", (now + timedelta(hours=6)).isoformat()).order("target_at").execute().data]
    text = demo_text(name, fc)
    return {"title": TITLE, "text": text, "sent": deliver(db, uid, bool(rows) and wants_kakao(rows[0]["settings"]), text)}


# ── 보낼 알림 고르기 (1시간마다, backend/verify.py 의 /api/cron/verify 가 부른다) ──
def in_window(place: dict, now: datetime) -> bool:
    h, time = now.hour, place["time"]
    if time == "custom":
        a, b = place["from_h"], place["to_h"]
        return a <= h < b if a < b else h >= a or h < b
    if time == "day":
        return now.weekday() < 5 and 8 <= h < 18
    if time == "night":
        return h >= 18 or h < 8
    return True


def plan_alerts(st: dict, home_zone: str | None, fc: dict, now: datetime, sent: list[dict], names: dict) -> list[dict]:
    """한 사람에게 지금 보낼 알림. 짙어지기 전 미리 알림은 설정과 상관없이 늘 보낸다(미리 알아야 창문을 닫을 수 있다). fc: 동 → [{t(KST), risk, base_risk, adjusted_at}] 시각순. sent: 지난 24시간 보낸 기록(zone_id, kind, sent_at).
    우리 집은 하루 종일, 추가한 장소는 고른 시간대에만 보낸다. 하루 최대 횟수를 넘기지 않는다."""
    if not st.get("on"):
        return []
    places = ([{"zone": home_zone, "time": "always"}] if home_zone else []) + [p for p in st.get("places", []) if p.get("on")]
    zones = list(dict.fromkeys(p["zone"] for p in places if in_window(p, now)))
    # 1단계는 "냄새 거의 없음"이라 다가온다고 알릴 일이 없다. 1을 고르면 2단계부터와 똑같이 보낸다
    lv, what, hour = max(st["lv"], 2), st["what"], now.replace(minute=0, second=0, microsecond=0)
    today = sum(1 for s in sent if s["sent_at"] >= now.replace(hour=0, minute=0, second=0, microsecond=0))
    room = st["max"] - today if st["max"] else 99
    recent = lambda z, k, span=AGAIN: any(s["zone_id"] == z and s["kind"] == k and now - s["sent_at"] < span for s in sent)
    out = []
    for z in zones:
        rows = fc.get(z, [])
        at = {r["t"]: r for r in rows}
        cur, prev = at.get(hour), at.get(hour - timedelta(hours=1))
        ahead = [r for r in rows if now < r["t"] <= now + timedelta(minutes=st["lead"] + 60)]
        n = names.get(z, "우리 동네")
        peak = next((r for r in ahead if r["risk"] >= max(lv, cur["risk"] + 1 if cur else 0)), None)  # 이미 고른 단계여도 더 짙어지면 알린다
        if peak and not recent(z, "before"):
            out.append({"zone_id": z, "kind": "before", "risk": peak["risk"],
                        "text": f"[{n}] {peak['t'].hour}시쯤 {peak['risk']}단계 {WORD[peak['risk']]}으로 예측돼요. 창문을 미리 닫아 두세요."})
        if what.get("clear") and cur and prev and prev["risk"] >= lv > cur["risk"] and not recent(z, "clear"):
            out.append({"zone_id": z, "kind": "clear", "risk": cur["risk"],
                        "text": f"[{n}] 냄새가 옅어질 것으로 예측돼요. 지금 10분 정도 환기하기 좋아요."})
        if what.get("neigh") and not recent(z, "neigh"):
            up = next((r for r in rows if r.get("adjusted_at") and r["t"] >= hour and r["risk"] >= lv and r["risk"] > r["base_risk"]  # 제보로 내린 예보는 뺀다
                       and now - r["adjusted_at"] < timedelta(hours=1)), None)
            if up:
                out.append({"zone_id": z, "kind": "neigh", "risk": up["risk"],
                            "text": f"[{n}] 이웃 제보로 예보를 {up['risk']}단계 {WORD[up['risk']]}으로 올렸어요. 창문을 닫아 두세요."})
        if what.get("daily") and now.hour == 18 and not recent(z, "daily", timedelta(hours=20)):
            nxt = [r for r in rows if r["t"].date() == (now + timedelta(days=1)).date()]
            if nxt:
                top = max(nxt, key=lambda r: r["risk"])
                tail = "창문을 그 시간 전에 닫아 두세요." if top["risk"] >= lv else "고른 단계까지는 오르지 않을 것으로 예측돼요."
                out.append({"zone_id": z, "kind": "daily", "risk": top["risk"],
                            "text": f"[{n}] 내일 낮까지 가장 짙은 때는 {top['t'].hour}시쯤 {top['risk']}단계 {WORD[top['risk']]}이에요. {tail}"})
    return out[:max(room, 0)]


def send_due(now: datetime) -> dict:
    """알림을 켠 사람마다 보낼 알림을 골라 보낸다. 보내기 전에 기록해 두어 중간에 멈춰도 같은 알림이 또 가지 않는다. 못 보냈으면 기록을 지운다."""
    db = get_db()
    users = [r for r in db.table("alert_settings").select("user_id,settings").execute().data if r["settings"].get("on")]
    if not users:
        return {"users": 0, "sent": 0}
    ids = [u["user_id"] for u in users]
    homes = {p["id"]: p["home_zone_id"] for p in db.table("profiles").select("id,home_zone_id").in_("id", ids).execute().data}
    names = {z["id"]: z["name"] for z in db.table("zones").select("id,name").execute().data}
    fc = {}
    for r in pages(db.table("latest_forecasts").select("zone_id,target_at,risk,base_risk,adjusted_at")
                   .gte("target_at", (now - timedelta(hours=2)).isoformat()).lte("target_at", (now + timedelta(hours=30)).isoformat())
                   .order("target_at").order("zone_id")):  # 49개 동이면 1000줄을 넘는다
        fc.setdefault(r["zone_id"], []).append({"t": datetime.fromisoformat(r["target_at"]).astimezone(KST), "risk": r["risk"],
                                                "base_risk": r["base_risk"], "adjusted_at": datetime.fromisoformat(r["adjusted_at"]) if r.get("adjusted_at") else None})
    log = {}
    for s in (db.table("alert_log").select("user_id,zone_id,kind,sent_at").in_("user_id", ids)
              .gte("sent_at", (now - timedelta(days=1)).isoformat()).execute().data):
        log.setdefault(s["user_id"], []).append({**s, "sent_at": datetime.fromisoformat(s["sent_at"]).astimezone(KST)})
    sent = 0
    for u in users:
        for m in plan_alerts(u["settings"], homes.get(u["user_id"]), fc, now, log.get(u["user_id"], []), names):
            kakao = wants_kakao(u["settings"])
            row = db.table("alert_log").insert({"user_id": u["user_id"], "zone_id": m["zone_id"], "kind": m["kind"],
                                                "channel": "kakao" if kakao else "browser"}).execute().data[0]  # kakao 는 기기와 카카오톡에 함께 보낸 것
            if deliver(db, u["user_id"], kakao, m["text"]):
                sent += 1
            else:
                db.table("alert_log").delete().eq("id", row["id"]).execute()
    return {"users": len(users), "sent": sent}

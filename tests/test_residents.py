import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from backend import residents, server

ZONES = [{"id": "27170610", "name": "비산7동", "gu": "서구"}, {"id": "27170640", "name": "평리3동", "gu": "서구"},
         {"id": "27230790", "name": "노원동", "gu": "북구"}]  # 행정동(행정기관코드 앞 8자리)


class ResidentsTest(unittest.TestCase):
    def test_zone_of(self):
        road = {"level2": "서구", "level3": "평리동", "level4L": "국채보상로", "level4LC": "", "level4AC": "2717064000"}
        parcel = {"level2": "서구", "level3": "", "level4L": "비산동", "level4LC": "2717010200117080003", "level4AC": "2717061000"}
        self.assertEqual(residents.zone_of(road, ZONES)["id"], "27170640")   # 도로명도 행정동 코드로 찾는다(서구청 주소: 평리3동)
        self.assertEqual(residents.zone_of(parcel, ZONES)["id"], "27170610")
        self.assertIsNone(residents.zone_of({**road, "level4AC": "2717052500"}, ZONES))  # 목록에 없는 동
        self.assertIsNone(residents.zone_of({**parcel, "level4AC": ""}, ZONES))  # 법정동 코드(옛 번호)로는 찾지 않는다

    @patch.dict(os.environ, {"HOUSEHOLD_SECRET": "test"})
    def test_household_key(self):
        k = residents.household_key("대구광역시 서구 국채보상로 257", "101동 1001호")
        self.assertEqual(k, residents.household_key("대구광역시 서구 국채보상로257", "101동1001호"))
        self.assertNotEqual(k, residents.household_key("대구광역시 서구 국채보상로 257", "101동 1002호"))
        self.assertNotIn("257", k)

    def test_login_required(self):
        client = TestClient(server.app)
        self.assertEqual(client.get("/api/me").status_code, 401)
        self.assertEqual(client.put("/api/me/home", json={"address": "대구 서구"}).status_code, 401)

    @patch.dict(os.environ, {"HOUSEHOLD_SECRET": "test"})
    def test_set_home_saves_no_address(self):
        db = MagicMock()
        db.table.return_value.select.return_value.eq.return_value.execute.return_value.data = []
        found = {"refined": {"text": "대구광역시 서구 국채보상로 257 (평리동)",
                             "structure": {"level2": "서구", "level3": "평리동", "level4L": "국채보상로", "level4LC": "", "level4AC": "2717064000"}},
                 "result": {"point": {"x": "128.5592788", "y": "35.8723400"}}}
        with patch.object(residents, "get_db", return_value=db), patch.object(residents, "current_user_id", return_value="u1"), \
                patch.object(residents, "geocode", return_value=found), patch.object(residents, "all_zones", return_value=ZONES):
            r = TestClient(server.app).put("/api/me/home", json={"address": "대구 서구 국채보상로 257", "detail": "101동"})
        self.assertEqual(r.json()["home"], {"zone_id": "27170640", "zone_name": "평리3동", "gu": "서구", "in_service": True,
                                            "lat": 35.872, "lon": 128.559})
        saved = db.table.return_value.upsert.call_args.args[0]
        self.assertEqual(set(saved), {"id", "home_zone_id", "home_lat", "home_lon", "household_key"})  # 주소와 role은 저장하지 않음
        self.assertNotIn("국채보상로", str(saved))

    def test_address_search_daegu_only_with_service_flag(self):
        found = (("대구광역시 서구 국채보상로 257 (평리동)", "평리동 1230-9", "", 35.87, 128.56),
                 ("대구광역시 서구 국채보상로 257 (평리동)", "평리동 1230-9", "", 35.87, 128.56),   # 같은 주소 건물이 여럿이면 하나만
                 ("대구광역시 중구 국채보상로 100 (동인동)", "동인동 1-1", "", 35.87, 128.6),       # 서비스 지역 밖도 보여 준다
                 ("경기도 안양시 동안구 관악대로 157 (비산동)", "비산동 1", "", 37.4, 126.9),        # 대구 밖은 뺀다
                 ("국채보상로 10", "대구광역시 서구 평리동 1-2", "", 35.87, 128.55),                # 도로명에 도시 이름이 없으면 지번으로 저장한다
                 ("", "", "주소 없는 장소", None, None))                                         # 주소가 없으면 뺀다
        with patch.object(residents, "all_zones", return_value=ZONES), patch.object(residents, "search_vworld", return_value=found) as ask:
            r = TestClient(server.app).post("/api/address/search", json={"q": "국채보상로"})
        items = r.json()["items"]
        self.assertEqual([(x["road"], x["in_service"]) for x in items],
                         [("대구 서구 국채보상로 257", True), ("대구 중구 국채보상로 100", False), ("국채보상로 10", True)])
        self.assertEqual(items[2]["address"], "대구광역시 서구 평리동 1-2")
        self.assertEqual({x.args[0] for x in ask.call_args_list}, {"대구 국채보상로"})  # 전국 10건에 대구 주소가 밀려나지 않게
        self.assertEqual(items[0]["address"], "대구광역시 서구 국채보상로 257 (평리동)")  # 가입할 때 그대로 보내 위치를 찾는다
        self.assertEqual((items[0]["lat"], items[0]["lon"]), (35.87, 128.56))  # 첫 화면 지도에서 그 자리로 간다

    def test_address_search_order(self):
        self.assertEqual(residents.search_order("비산동 1708")[0], ("address", "parcel"))
        self.assertEqual(residents.search_order("국채보상로 257")[0], ("address", "road"))
        self.assertIn(("place", ""), residents.search_order("평리푸르지오"))  # 아파트 이름으로도 찾는다

    @patch.dict(os.environ, {"HOUSEHOLD_SECRET": "test"})
    def test_signup(self):
        body = {"email": "Me@Example.kr", "password": "abcd1234", "address": "대구 서구 국채보상로 257", "detail": "",
                "agree_terms": True, "agree_address": True}
        row = {"home_zone_id": "27170640", "home_lat": 35.872, "home_lon": 128.559, "household_key": "k"}
        db = MagicMock()
        db.auth.admin.create_user.return_value.user.id = "u1"
        with patch.object(residents, "get_db", return_value=db), patch.object(residents, "all_zones", return_value=ZONES), \
                patch.object(residents, "home_row", return_value=row):
            client = TestClient(server.app)
            self.assertEqual(client.post("/api/signup", json={**body, "agree_address": False}).status_code, 422)  # 필수 동의 없음
            self.assertEqual(client.post("/api/signup", json={**body, "password": "short"}).status_code, 422)
            for bad in ("12345678", "abcdefgh", "abcd 1234"):  # 숫자만, 영문만, 띄어쓰기
                self.assertEqual(client.post("/api/signup", json={**body, "password": bad}).status_code, 422)
            self.assertEqual(client.post("/api/signup", json=body).status_code, 200)
        self.assertEqual(db.auth.admin.create_user.call_args.args[0]["email"], "me@example.kr")
        self.assertEqual(db.table.return_value.upsert.call_args.args[0], {"id": "u1", **row})

    def test_signup_mail_confirm_switch(self):
        """SIGNUP_MAIL_CONFIRM=1 이면 메일을 확인하기 전에는 로그인할 수 없는 계정으로 만든다."""
        body = {"email": "me@example.kr", "password": "abcd1234", "address": "대구 서구 국채보상로 257", "agree_terms": True, "agree_address": True}
        for value, confirm in (("", False), ("1", True)):
            db = MagicMock()
            with patch.dict(os.environ, {"SIGNUP_MAIL_CONFIRM": value}), patch.object(residents, "get_db", return_value=db), \
                    patch.object(residents, "all_zones", return_value=ZONES), patch.object(residents, "home_row", return_value={}):
                r = TestClient(server.app).post("/api/signup", json=body)
            self.assertEqual(r.json(), {"ok": True, "confirm": confirm})
            self.assertEqual(db.auth.admin.create_user.call_args.args[0]["email_confirm"], not confirm)

    def test_address_search_is_limited_per_place(self):
        """한 곳에서 1분에 정한 횟수까지만 브이월드를 부른다. 다른 곳은 막히지 않는다."""
        with patch.object(residents, "search_vworld", return_value=()), patch.object(residents, "_calls", (0, residents.Counter())), \
                patch.object(residents.time, "time", return_value=6000.0) as now:
            c = TestClient(server.app)
            ask = lambda ip: c.post("/api/address/search", json={"q": "국채보상로"}, headers={"x-forwarded-for": ip}).status_code  # noqa: E731
            self.assertEqual({ask("1.1.1.1") for _ in range(residents.PER_MINUTE)}, {200})
            self.assertEqual((ask("1.1.1.1"), ask("2.2.2.2")), (429, 200))
            now.return_value = 6060.0
            self.assertEqual(ask("1.1.1.1"), 200)  # 1분이 지나면 다시 된다

    @patch.dict(os.environ, {"HOUSEHOLD_SECRET": "test"})
    def test_signup_existing_email(self):
        db = MagicMock()
        db.auth.admin.create_user.side_effect = Exception("A user with this email address has already been registered")
        with patch.object(residents, "get_db", return_value=db), patch.object(residents, "all_zones", return_value=ZONES), \
                patch.object(residents, "home_row", return_value={}):
            r = TestClient(server.app).post("/api/signup", json={"email": "a@b.kr", "password": "abcd1234", "address": "대구 서구 국채보상로 257",
                                                                  "agree_terms": True, "agree_address": True})
        self.assertEqual(r.status_code, 409)
        db.table.return_value.upsert.assert_not_called()

    def test_home_changes_once_in_30_days(self):
        new = {"home_zone_id": "27170640", "home_lat": 35.872, "home_lon": 128.559, "household_key": "new"}
        ago = lambda days: (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()

        def put(old):
            db = MagicMock()
            db.table.return_value.select.return_value.eq.return_value.execute.return_value.data = old
            with patch.object(residents, "get_db", return_value=db), patch.object(residents, "current_user_id", return_value="u1"), \
                    patch.object(residents, "all_zones", return_value=ZONES), patch.object(residents, "home_row", return_value=new):
                r = TestClient(server.app).put("/api/me/home", json={"address": "대구 서구 국채보상로 257"})
            return r, db.table.return_value.upsert

        row = {"home_lat": 35.8, "household_key": "old", "home_changed_at": None}
        for first in ([], [{**row, "home_lat": None, "household_key": None}], [{**row, "household_key": "new", "home_changed_at": ago(1)}]):
            r, upsert = put(first)  # 처음 넣는 주소와 같은 집은 횟수에 세지 않는다
            self.assertEqual(r.status_code, 200)
            self.assertNotIn("home_changed_at", upsert.call_args.args[0])
        for ok in (None, ago(31)):
            r, upsert = put([{**row, "home_changed_at": ok}])
            self.assertEqual(r.status_code, 200)
            self.assertIn("home_changed_at", upsert.call_args.args[0])
        r, upsert = put([{**row, "home_changed_at": ago(29)}])
        self.assertEqual(r.status_code, 409)
        self.assertIn("30일에 한 번", r.json()["detail"])
        upsert.assert_not_called()

    def test_home_locked_until(self):
        now = datetime(2026, 12, 31, tzinfo=timezone.utc)
        self.assertIsNone(residents.home_locked_until("2026-12-01T00:00:00+00:00", now))  # 딱 30일이면 바꿀 수 있다
        self.assertEqual(residents.home_locked_until("2026-12-01T20:00:00+00:00", now).strftime("%m-%d %H:%M"), "01-01 05:00")  # 한국 시간

    @patch.dict(os.environ, {"HOUSEHOLD_SECRET": "test"})
    def test_set_home_outside_service_area(self):
        db = MagicMock()
        db.table.return_value.select.return_value.execute.return_value.data = ZONES
        db.table.return_value.select.return_value.eq.return_value.execute.return_value.data = []
        def put(city, code):
            found = {"refined": {"text": f"{city} 어딘가 1", "structure": {"level4AC": code}}, "result": {"point": {"x": "128.6", "y": "35.85"}}}
            with patch.object(residents, "get_db", return_value=db), patch.object(residents, "current_user_id", return_value="u1"), \
                    patch.object(residents, "geocode", return_value=found):
                return TestClient(server.app).put("/api/me/home", json={"address": f"{city} 어딘가 1"})
        for city, code in (("서울특별시", "1114055000"), ("경산시", "4729051000"), ("알 수 없음", "")):  # 대구 밖은 저장하지 않는다
            r = put(city, code)
            self.assertEqual((r.status_code, r.json()["detail"]), (422, "숨길은 대구 주소만 등록할 수 있어요."))
        db.table.return_value.upsert.assert_not_called()
        r = put("대구광역시 수성구", "2726051000")  # 대구 안이면 예보 동 밖이어도 저장하고 동을 비운다
        self.assertEqual(r.json()["home"], {"zone_id": None, "zone_name": None, "gu": None, "in_service": False, "lat": 35.85, "lon": 128.6})
        self.assertIsNone(db.table.return_value.upsert.call_args.args[0]["home_zone_id"])


class LoginCheckTest(unittest.TestCase):
    def check(self, *results):
        db = MagicMock()
        db.auth.get_user.side_effect = results
        with patch.object(residents, "get_db", return_value=db):
            try:
                return residents.current_user_id("Bearer t"), db.auth.get_user.call_count
            except residents.HTTPException as e:
                return e.status_code, db.auth.get_user.call_count

    def test_only_a_rejected_token_is_expired(self):
        from supabase_auth.errors import AuthApiError, AuthRetryableError
        ok = MagicMock(**{"user.id": "u1"})
        cut, busy = AuthRetryableError("connection reset", 0), AuthApiError("too many", 429, None)
        self.assertEqual(self.check(cut, ok), ("u1", 2))        # 잠깐 끊기면 다시 물어 통과
        self.assertEqual(self.check(cut, cut), (503, 2))        # 계속 안 되면 '만료'라고 하지 않는다
        self.assertEqual(self.check(busy, busy), (503, 2))
        self.assertEqual(self.check(AuthApiError("bad jwt", 403, "bad_jwt")), (401, 1))


if __name__ == "__main__":
    unittest.main()

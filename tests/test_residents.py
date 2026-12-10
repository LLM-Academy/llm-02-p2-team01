import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from backend import residents, server

ZONES = [{"id": "27170102", "name": "비산동", "gu": "서구"}, {"id": "27170103", "name": "평리동", "gu": "서구"},
         {"id": "27230109", "name": "노원동3가", "gu": "북구"}]


class ResidentsTest(unittest.TestCase):
    def test_zone_of(self):
        road = {"level2": "서구", "level3": "평리동", "level4L": "국채보상로", "level4LC": ""}
        parcel = {"level2": "서구", "level3": "", "level4L": "비산동", "level4LC": "2717010200117080003"}
        self.assertEqual(residents.zone_of(road, ZONES)["id"], "27170103")
        self.assertEqual(residents.zone_of(parcel, ZONES)["id"], "27170102")
        self.assertIsNone(residents.zone_of({**road, "level2": "중구"}, ZONES))  # 같은 이름이어도 다른 구는 아님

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
        db.table.return_value.select.return_value.execute.return_value.data = ZONES
        found = {"refined": {"text": "대구광역시 서구 국채보상로 257 (평리동)",
                             "structure": {"level2": "서구", "level3": "평리동", "level4L": "국채보상로", "level4LC": ""}},
                 "result": {"point": {"x": "128.5592788", "y": "35.8723400"}}}
        with patch.object(residents, "get_db", return_value=db), patch.object(residents, "current_user_id", return_value="u1"), \
                patch.object(residents, "geocode", return_value=found):
            r = TestClient(server.app).put("/api/me/home", json={"address": "대구 서구 국채보상로 257", "detail": "101동"})
        self.assertEqual(r.json()["home"], {"zone_id": "27170103", "zone_name": "평리동", "gu": "서구", "in_service": True,
                                            "lat": 35.872, "lon": 128.559})
        saved = db.table.return_value.upsert.call_args.args[0]
        self.assertEqual(set(saved), {"id", "home_zone_id", "home_lat", "home_lon", "household_key"})  # 주소와 role은 저장하지 않음
        self.assertNotIn("국채보상로", str(saved))

    @patch.dict(os.environ, {"HOUSEHOLD_SECRET": "test"})
    def test_set_home_outside_service_area(self):
        db = MagicMock()
        db.table.return_value.select.return_value.execute.return_value.data = ZONES
        found = {"refined": {"text": "서울특별시 중구 세종대로 110", "structure": {"level2": "중구", "level3": "태평로1가", "level4LC": ""}},
                 "result": {"point": {"x": "126.9779692", "y": "37.5662952"}}}
        with patch.object(residents, "get_db", return_value=db), patch.object(residents, "current_user_id", return_value="u1"),                 patch.object(residents, "geocode", return_value=found):
            r = TestClient(server.app).put("/api/me/home", json={"address": "서울 중구 세종대로 110"})
        self.assertEqual(r.json()["home"], {"zone_id": None, "zone_name": None, "gu": None, "in_service": False, "lat": 37.566, "lon": 126.978})
        self.assertIsNone(db.table.return_value.upsert.call_args.args[0]["home_zone_id"])


if __name__ == "__main__":
    unittest.main()

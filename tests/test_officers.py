import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from backend import officers, server


def officer_me(rows):
    db = MagicMock()
    db.table.return_value.select.return_value.eq.return_value.execute.return_value.data = rows
    with patch.object(officers, "get_db", return_value=db), patch.object(officers, "current_user_id", return_value="u1"):
        return TestClient(server.app).get("/api/officer/me", headers={"Authorization": "Bearer t"})


class OfficersTest(unittest.TestCase):
    def test_login_required(self):
        self.assertEqual(TestClient(server.app).get("/api/officer/me").status_code, 401)

    def test_resident_gets_permission_message(self):
        r = officer_me([])  # officers 표에 없는 일반 회원
        self.assertEqual(r.status_code, 403)
        self.assertIn("권한이 필요", r.json()["detail"])

    def test_inactive_officer_blocked(self):
        r = officer_me([{"active": False}])
        self.assertEqual(r.status_code, 403)
        self.assertIn("사용이 중지", r.json()["detail"])

    def test_active_officer(self):
        r = officer_me([{"active": True}])
        self.assertEqual(r.json(), {"role": "officer"})


if __name__ == "__main__":
    unittest.main()

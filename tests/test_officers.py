import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from backend import admins, officers, server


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


class OfficerPasswordTest(unittest.TestCase):
    def post(self, rows, role="admin", password="new-password-1", fail=None):
        db = MagicMock()
        tables = {"profiles": [{"role": role}], "officers": rows}
        db.table.side_effect = lambda name: MagicMock(**{"select.return_value.eq.return_value.execute.return_value.data": tables[name]})
        db.auth.admin.update_user_by_id.side_effect = fail
        with patch.object(admins, "get_db", return_value=db), patch.object(admins, "current_user_id", return_value="a1"):
            r = TestClient(server.app).post("/api/admin/officers/password", json={"login_id": "seogu_01", "password": password})
        return r, db.auth.admin.update_user_by_id

    def test_admin_resets(self):
        r, update = self.post([{"id": "o1", "active": True}])
        self.assertEqual((r.status_code, r.json()), (200, {"ok": True}))
        update.assert_called_once_with("o1", {"password": "new-password-1"})

    def test_others_cannot(self):
        self.assertEqual(TestClient(server.app).post("/api/admin/officers/password",
                                                     json={"login_id": "seogu_01", "password": "new-password-1"}).status_code, 401)
        for role in ("resident", "officer"):
            r, update = self.post([{"id": "o1", "active": True}], role=role)
            self.assertEqual(r.status_code, 403)
            update.assert_not_called()

    def test_refused(self):
        for rows, pw, code in (([], "new-password-1", 404), ([{"id": "o1", "active": False}], "new-password-1", 409),
                               ([{"id": "o1", "active": True}], "short", 422)):
            r, update = self.post(rows, password=pw)
            self.assertEqual(r.status_code, code)
            update.assert_not_called()
        self.assertEqual(self.post([{"id": "o1", "active": True}], fail=Exception("x"))[0].status_code, 400)


if __name__ == "__main__":
    unittest.main()

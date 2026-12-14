"""화면 파일은 Cache-Control: no-cache 로 보낸다(배포 뒤 예전 js 를 쓰지 않게) — backend/server.py"""
import unittest

from fastapi.testclient import TestClient

from backend import server


class StaticCacheTest(unittest.TestCase):
    def test_screen_files_are_revalidated(self):
        c = TestClient(server.app)
        for path in ("/", "/screens/login.html"):
            r = c.get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assertEqual(r.headers.get("cache-control"), "no-cache", path)

    def test_api_is_left_alone(self):
        r = TestClient(server.app).get("/api/cron/verify")
        self.assertNotEqual(r.headers.get("cache-control"), "no-cache")


if __name__ == "__main__":
    unittest.main()

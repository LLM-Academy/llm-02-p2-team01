"""서버에 미들웨어를 두지 않는다 — backend/server.py
미들웨어가 있으면 Vercel이 화면·지도 자료를 CDN에 올리지 않고 서버로 보내 무료 전송 한도를 다 쓴다(2026-12-23 사이트 멈춤)."""
import unittest

from fastapi.testclient import TestClient

from backend import server


class StaticCacheTest(unittest.TestCase):
    def test_no_middleware(self):
        self.assertEqual(server.app.user_middleware, [])

    def test_screen_files_are_served(self):
        c = TestClient(server.app)
        for path in ("/", "/screens/login.html", "/data/data.js"):
            self.assertEqual(c.get(path).status_code, 200, path)


if __name__ == "__main__":
    unittest.main()

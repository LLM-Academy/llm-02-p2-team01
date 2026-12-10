import sys
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from backend import server


class ServerTest(unittest.TestCase):
    def test_screen_and_wind(self):
        client = TestClient(server.app)
        self.assertIn("숨길", client.get("/").text)
        self.assertEqual(client.get("/data/data.js").status_code, 200)
        self.assertEqual(client.get("/.env").status_code, 404)
        with patch.object(server.wind, "cached", return_value=None):  # 기상청을 부르지 않는다
            r = client.get("/wind.json")
        self.assertEqual((r.json()["timeline"], r.json()["stale"]), ([], True))

    def test_vercel_versions_match_requirements(self):
        deps = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
        lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(set(deps), set(lines))


if __name__ == "__main__":
    unittest.main()

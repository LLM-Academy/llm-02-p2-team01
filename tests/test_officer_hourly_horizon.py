"""구청 화면(public.html) 시간별 예보: 앞으로 1·3·6시간 예측을 고른다(처음에는 6시간). 12시간·전체는 두지 않는다.

실행: .venv/bin/python -m unittest discover -s tests
"""
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / "prototype" / "screens" / "public.html").read_text(encoding="utf-8")


class HourlyHorizonTest(unittest.TestCase):
    def test_horizons_are_1_3_6(self):
        self.assertIn("const HORIZONS = [1, 3, 6];", PAGE)
        self.assertIn("if (!HORIZONS.includes(S.horizon)) S.horizon = 6;", PAGE)
        self.assertNotIn('[12, "12시간"]', PAGE)
        self.assertNotIn('[0, "전체"]', PAGE)


if __name__ == "__main__":
    unittest.main()

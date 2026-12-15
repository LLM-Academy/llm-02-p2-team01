"""구청 화면 「예보 정확도」 칸의 단계 일치율·평균 오차(level_error)를 본다.

- 서버(backend/verify.py level_errors)가 내는 이름 그대로 읽는다.
- 실제 단계(observed_level)가 있는 칸만 센다. 그래서 「채점한 ○칸」은 level_error 의 n 이다.
"""
import copy
import unittest
from datetime import datetime, timezone

from backend.verify import level_errors
from tests.test_officer_verify import NODE, live, render


def with_level(n_new: int) -> dict:
    v = copy.deepcopy(live(datetime.now(timezone.utc)))
    pred, truth = [2] * (n_new - 4) + [2, 3, 2, 4], [2] * (n_new - 4) + [3, 4, 4, 4]
    v["live"]["metrics"]["level_error"] = level_errors(pred, truth)
    return v


@unittest.skipUnless(NODE, "node 가 없어 화면 확인을 건너뛴다")
class LevelErrorTest(unittest.TestCase):
    def test_server_field_names(self):
        self.assertEqual(set(level_errors([2], [3])), {"n", "mae", "exact", "within1", "events", "event_mae", "event_bias"})

    def test_level_error_numbers(self):
        h = render(with_level(1000))
        # 1000칸 가운데 3칸이 틀림(1·1·2단계): 평균 0.004단계, 단계 일치율 99.7%
        for t in (">단계 일치율<", ">99.7%<", ">평균 오차<", ">0.00단계<"):
            self.assertIn(t, h)


if __name__ == "__main__":
    unittest.main()

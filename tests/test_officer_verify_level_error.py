"""구청 화면 "예측 검증" 칸의 단계 오차(level_error)와 정답 기준이 섞인 기간 안내를 본다.

- 서버(backend/verify.py level_errors)가 내는 이름 그대로 읽는다.
- 실제 단계(observed_level)가 있는 칸만 지금 기준으로 채점한 칸이다. 나머지가 있으면 예전 기준이 섞였다고 알린다.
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
        # 1000칸 가운데 3칸이 틀림(1·1·2단계): 평균 0.004, 맞힘 99.7%, 1단계 안 99.9%, 실제 3단계 이상 4칸 평균 1단계 낮게
        for t in ("단계 오차", ">0.00단계<", ">99.7%<", ">99.9%<", "실제 3단계 이상 4칸", "평균 1.00단계 낮게 예보"):
            self.assertIn(t, h)
        self.assertNotIn("정답 기준을 바꾸기 전", h, "모든 칸이 지금 기준이면 안내를 띄우지 않는다")

    def test_mixed_rule_note(self):
        h = render(with_level(300))
        self.assertIn("채점한 1,000칸 가운데 700칸은 정답 기준을 바꾸기 전에 채점해", h)
        self.assertIn("지금 기준(악취 농도 3단계 이상)으로 채점한 칸은 300칸", h)

    def test_old_results_only(self):
        h = render(live(datetime.now(timezone.utc)))  # level_error 가 없는 예전 결과
        self.assertIn("채점한 1,000칸 가운데 1,000칸은 정답 기준을 바꾸기 전에 채점해", h)
        self.assertIn("아직 지금 기준으로 채점한 칸이 없어요", h)


if __name__ == "__main__":
    unittest.main()

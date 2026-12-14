"""악취 단위 하나로 맞추기: 센서 ppm → 희석배수(OU), OU → 1~5단계. 확산 계산(scripts/odor_model_v1.py)과 센서 동 학습 모델이 같이 쓴다.

- 희석배수 ≈ OU: 냄새를 못 느낄 때까지 깨끗한 공기로 묽힌 배수(악취방지법 공기희석관능법) = 1 OU 가 처음 느끼는 농도인 단위(EN 13725).
- 단계 경계(가정값 없음): 1 OU 최소감지(정의) · 10·15·20 OU 악취방지법 복합악취 배출허용기준(부지경계선)
  엄격한 기준 하한(기타지역 10배) · 기타지역 15배 · 공업지역 20배. 법 기준은 공장 경계 값이라, 동네에 이 값이 있으면
  "공장 경계에서도 허용되지 않는 농도"라는 뜻이다.
- ppm → OU: 서구청 대기정보시스템 설정값(희석배수인수 A·B, 공공데이터 '대구광역시 서구_대기정보시스템 기타설정값 정보' 2026-03-31)
  OU = A × (ppb)^B. 물질 코드는 서구청 지도 화면 코드에서 확인(0x5000 NH₃, 0x5100 H₂S, 0x5900 TVOC).
  검산: 지정악취 공업지역 기준 NH₃ 2ppm → 18 OU, H₂S 0.06ppm → 18 OU, 서구청 TVOC 기준 1.27ppm → 13 OU (법 20배와 비슷).
- 여러 물질은 가장 큰 값을 쓴다(서구청 화면의 악취 단계 계산도 세 물질 중 가장 큰 값을 쓴다).
"""
import bisect

OU_EDGES = [1.0, 10.0, 15.0, 20.0]
OU_COEF = {"NH₃": (0.004586, 1.08901), "H₂S": (1.14982, 0.67491), "TVOC": (0.000001, 2.29311)}


def ou_of(item: str, ppm: float) -> float | None:
    """센서 한 물질 값(ppm) → OU. 모르는 물질이나 빈 값·음수는 None."""
    if item not in OU_COEF or ppm is None or ppm < 0:
        return None
    a, b = OU_COEF[item]
    return a * (ppm * 1000) ** b


def level_of_ou(ou: float) -> int:
    """OU → 1~5단계. 1 미만 1단계, 1~10 2단계, 10~15 3단계, 15~20 4단계, 20 이상 5단계."""
    return bisect.bisect(OU_EDGES, ou) + 1


def ppm_at(item: str, ou: float) -> float:
    """그 물질이 혼자서 ou(OU)가 되는 ppm. 센서 기준값 파일(sensor_ref.json)의 '3단계(10 OU) 기준 ppm' 이다."""
    a, b = OU_COEF[item]
    return (ou / a) ** (1 / b) / 1000

-- 예측 검증에 단계 오차를 더한다. 센서 값을 서구청 환산식으로 희석배수(OU)로 바꿔 1~5단계로 나눈 실제 단계(backend/odor_units.py).
-- 예전 채점 줄은 비워 둔다(없는 값). 지우는 칸은 없다.
alter table public.forecast_checks add column observed_level smallint check (observed_level between 1 and 5);
comment on column public.forecast_checks.observed_level is '실제 단계: 그 동 센서·물질 가운데 가장 큰 OU 를 1·10·15·20 OU 경계로 나눈 1~5단계';
comment on column public.forecast_checks.observed is '실제 단계가 3단계(10 OU) 이상이었나. 2026-12-13 전 줄은 센서별 상위 백분위 기준';

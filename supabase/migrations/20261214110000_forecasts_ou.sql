-- 시간별 예보 그래프(첫 화면)가 단계 안의 높낮이까지 그리도록 예보마다 농도(OU, 희석배수)를 남긴다.
-- 센서 동은 학습 모델이 예측한 OU, 나머지 동은 확산 계산 OU(동 안 95번째 백분위수, 센서 실측 비율로 묽힌 값)다. 예전 줄은 비워 둔다. 지우는 자료는 없다.
alter table public.forecasts add column ou real check (ou >= 0);

-- 뷰는 만들 때의 칸만 보여 주므로 다시 만들어 ou 를 더한다(칸 순서는 그대로, ou 가 맨 끝). 권한은 그대로 남는다
create or replace view public.latest_forecasts with (security_invoker = true) as
select distinct on (zone_id, target_at) *
from public.forecasts
order by zone_id, target_at, issued_at desc;

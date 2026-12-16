-- 1) 같은 동·같은 시각의 예보는 1시간마다 새 줄이 쌓인다(하루 약 3만 줄). 화면·리포트·지난 예보는 가장 새 예보(latest_forecasts)만 보고,
--    예측 검증은 지난 48시간의 모든 발표를 채점해 forecast_checks 에 따로 남긴다. 그래서 예보 시각이 14일 지난 것은 가장 새 줄만 남긴다.
--    지워지는 자료: 14일 넘게 지난 시각의, 새 예보로 바뀐 옛 발표 줄. 지난 예보 화면과 채점 결과는 바뀌지 않는다.
-- 2) 아무 데서도 쓰지 않는 표와 함수를 지운다. wind_observations 는 비어 있다(2026-12-16 확인 0줄).
create or replace function public.prune_forecasts() returns bigint
language sql set search_path = '' as $$
  with gone as (
    delete from public.forecasts f
    where f.target_at < now() - interval '14 days'
      and exists (select 1 from public.forecasts n
                  where n.zone_id = f.zone_id and n.target_at = f.target_at and n.issued_at > f.issued_at)
    returning 1
  )
  select count(*) from gone
$$;
revoke execute on function public.prune_forecasts() from public, anon, authenticated;

create extension if not exists pg_cron with schema pg_catalog;
select cron.unschedule('soomgil-prune-forecasts') where exists (select 1 from cron.job where jobname = 'soomgil-prune-forecasts');
select cron.schedule('soomgil-prune-forecasts', '30 18 * * *', 'select public.prune_forecasts()');  -- 한국 시간 매일 03:30

drop function if exists public.count_reporters(text);
drop table if exists public.wind_observations;

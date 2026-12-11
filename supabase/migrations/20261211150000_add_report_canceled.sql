-- 주민이 자기 제보를 취소하면 지우지 않고 canceled 로 남긴다. 예보에 반영되기 전(pending, held, filtered)에만 취소할 수 있다.
alter table public.reports drop constraint reports_status_check;
alter table public.reports add constraint reports_status_check
  check (status in ('pending', 'applied', 'held', 'filtered', 'dismissed', 'canceled'));

-- 취소한 제보에는 합치지 않는다: 취소하고 30분 안에 같은 냄새를 다시 제보하면 새 제보로 저장한다. 나머지는 전과 같다.
create or replace function public.submit_report(
  p_user_id uuid, p_zone_id text, p_smell text, p_strength smallint,
  p_forecast_risk smallint default null, p_occurred_at timestamptz default now(), p_is_virtual boolean default false
) returns public.reports
language plpgsql set search_path = '' as $$
declare
  r public.reports;
begin
  -- 버튼을 빠르게 두 번 눌러도 한 건만 남도록 같은 계정의 제보를 차례로 처리한다
  perform pg_advisory_xact_lock(hashtextextended(p_user_id::text, 0));
  update public.reports set strength = p_strength, updated_at = now()
  where id = (
    select id from public.reports
    where user_id = p_user_id and zone_id = p_zone_id and smell = p_smell and status <> 'canceled'
      and is_virtual = p_is_virtual and created_at > now() - interval '30 minutes'
    order by created_at desc limit 1
  ) returning * into r;
  if not found then
    insert into public.reports (user_id, zone_id, smell, strength, forecast_risk, occurred_at, is_virtual)
    values (p_user_id, p_zone_id, p_smell, p_strength, p_forecast_risk, least(p_occurred_at, now()), p_is_virtual) returning * into r;
  end if;
  return r;
end $$;

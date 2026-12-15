-- 새 제보는 제보 확인 에이전트가 볼 때까지 보류(held)로 저장한다. 그래야 확인이 끝나기 전의 제보가 사람 수(3명)에 들어가지 않는다.
-- 확인이 끝나면 서버(backend/odor_reports.py submit)가 결과 상태(pending, held, filtered)로 바꾼다. 나머지는 전과 같고, 지우는 자료는 없다.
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
    insert into public.reports (user_id, zone_id, smell, strength, forecast_risk, occurred_at, is_virtual, status)
    values (p_user_id, p_zone_id, p_smell, p_strength, p_forecast_risk, least(p_occurred_at, now()), p_is_virtual, 'held') returning * into r;
  end if;
  return r;
end $$;

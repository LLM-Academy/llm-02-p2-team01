-- 제보 인원은 서로 다른 계정 수로 센다(AGENTS.md: 같은 건물 이웃도 계정이 다르면 따로 센다).
-- 동·호를 받지 않게 된 뒤로 household_key 는 같은 건물이면 같은 값이라, 예전 식(같은 집 = 1명)은 이웃을 1명으로 묶었다.
-- 서버(backend/odor_reports.py people_by_zone)는 이미 계정으로 센다. 이 함수는 지금 부르는 곳이 없지만 같은 규칙으로 맞춘다. 지우는 자료는 없다.
create or replace function public.count_reporters(p_zone_id text)
returns table (people bigint, has_virtual boolean)
language sql stable set search_path = '' as $$
  select count(distinct r.user_id), coalesce(bool_or(r.is_virtual), false)
  from public.reports r
  where r.zone_id = p_zone_id and r.created_at > now() - interval '30 minutes'
$$;

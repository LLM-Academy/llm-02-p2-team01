-- 제보 처리 구조: 주민 제보 → 숨길 관리자(admin)와 제보 확인 에이전트가 처리한다. 구청 담당자(officer)는 제보를 보지 않는다.

-- 숨길 관리자 역할. 계정은 scripts/create_admin.py 로 만든다.
alter table public.profiles drop constraint profiles_role_check;
alter table public.profiles add constraint profiles_role_check check (role in ('resident', 'officer', 'admin'));

-- 처리 상태
--   pending   에이전트가 괜찮다고 본 제보. 기준(같은 동 30분 안 서로 다른 3명)을 기다린다. 30분이 지나도 남으면 관리자가 처리한다
--   applied   예보에 반영됨 (handled_by: auto 자동, admin 관리자)
--   held      보류. 에이전트가 판단하지 못했거나, 기준은 채웠는데 예보가 없어 반영하지 못함. 관리자가 처리한다
--   filtered  에이전트가 거짓 제보로 보고 걸러 냄. 사람 수에 넣지 않는다. 관리자가 되살릴 수 있다
--   dismissed 관리자가 반영하지 않기로 함
alter table public.reports
  add column forecast_risk smallint check (forecast_risk between 1 and 5),  -- 제보를 누른 때 그 동 예보 단계
  add column occurred_at timestamptz not null default now(),                -- 냄새가 난 시각(주민이 고름). 30분 기준은 이 시각으로 센다
  add column status text not null default 'pending' check (status in ('pending', 'applied', 'held', 'filtered', 'dismissed')),
  add column ai_verdict text check (ai_verdict in ('ok', 'suspect', 'unsure')),  -- 제보 확인 에이전트의 판단
  add column ai_reason text check (char_length(ai_reason) <= 300),
  add column ai_facts jsonb,
  add column handled_by text check (handled_by in ('auto', 'admin')),
  add column admin_id uuid references public.profiles (id),
  add column handled_at timestamptz,
  add column handle_note text check (char_length(handle_note) <= 300);
create index reports_status_time on public.reports (status, created_at desc);

-- 제보 내용. 숨길 관리자만 본다. 주소와 좌표는 저장하지 않는다(위치는 reports.zone_id 동까지).
create table public.report_details (
  report_id bigint primary key references public.reports (id) on delete cascade,
  score smallint check (score between 1 and 10),                   -- 1~10 막대 값
  place text check (place in ('out', 'in')),                       -- 실외, 실내 유입
  other_smell text check (char_length(other_smell) <= 30),         -- 냄새 종류가 기타일 때 적은 글
  memo text check (char_length(memo) <= 200)
);
alter table public.report_details enable row level security;
revoke all on public.report_details from anon, authenticated;
grant select, insert, update, delete on public.report_details to service_role;

drop function public.submit_report(uuid, text, text, smallint, boolean);

-- 같은 계정이 30분 안에 같은 동·같은 냄새를 다시 제보하면 세기만 바꾼다. 처음 누를 때의 예보 단계와 처리 상태는 그대로 둔다.
create function public.submit_report(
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
    where user_id = p_user_id and zone_id = p_zone_id and smell = p_smell
      and is_virtual = p_is_virtual and created_at > now() - interval '30 minutes'
    order by created_at desc limit 1
  ) returning * into r;
  if not found then
    insert into public.reports (user_id, zone_id, smell, strength, forecast_risk, occurred_at, is_virtual)
    values (p_user_id, p_zone_id, p_smell, p_strength, p_forecast_risk, least(p_occurred_at, now()), p_is_virtual) returning * into r;
  end if;
  return r;
end $$;

revoke execute on function public.submit_report(uuid, text, text, smallint, smallint, timestamptz, boolean) from public, anon, authenticated;
grant execute on function public.submit_report(uuid, text, text, smallint, smallint, timestamptz, boolean) to service_role;

-- 숨길 기본 표: 동네, 회원, 제보, 바람, 예측, 설명, 구청 리포트
-- 화면은 DB에 직접 접속하지 않는다. 백엔드(service_role)만 읽고 쓴다.

create table public.zones (
  id text primary key,          -- 법정동 코드 8자리. prototype/data.js 의 zones 와 같다
  name text not null,
  gu text not null
);

-- 집 주소 글자는 저장하지 않는다. household_key 는 백엔드가 동·호까지 넣은 주소로 만든 암호화 값(HMAC)이다.
create table public.profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  role text not null default 'resident' check (role in ('resident', 'officer')),
  home_zone_id text references public.zones (id),
  home_lat double precision check (home_lat between -90 and 90),
  home_lon double precision check (home_lon between -180 and 180),
  household_key text check (household_key <> ''),
  created_at timestamptz not null default now(),
  check ((home_lat is null) = (home_lon is null))
);

-- 제보 위치는 동까지만 저장한다.
create table public.reports (
  id bigint generated always as identity primary key,
  user_id uuid not null references public.profiles (id) on delete cascade,
  zone_id text not null references public.zones (id),
  smell text not null check (smell in ('ironing', 'burnt', 'sewage', 'food', 'chemical', 'other')),
  strength smallint not null check (strength between 1 and 3),  -- 1 약함, 2 보통, 3 강함
  is_virtual boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index reports_zone_time on public.reports (zone_id, created_at desc);
create index reports_user_time on public.reports (user_id, created_at desc);

create table public.wind_observations (
  station_id integer not null,
  observed_at timestamptz not null,
  wind_dir real check (wind_dir between 0 and 360),  -- 바람이 불어오는 방향(도)
  wind_speed real not null check (wind_speed >= 0),  -- m/s
  primary key (station_id, observed_at)
);

-- 발표 시각(issued_at)별로 남겨야 나중에 "몇 시간 전 예보가 맞았는지" 잴 수 있다.
create table public.forecasts (
  zone_id text not null references public.zones (id),
  target_at timestamptz not null,
  issued_at timestamptz not null,
  base_risk smallint not null check (base_risk between 1 and 5),  -- 계산한 값
  risk smallint not null check (risk between 1 and 5),            -- 화면에 보일 값(제보 반영 후)
  adjusted_at timestamptz,                                        -- 제보를 반영한 시각. 없으면 반영 안 함
  wind_dir real check (wind_dir between 0 and 360),
  wind_speed real check (wind_speed >= 0),
  is_virtual boolean not null default false,
  primary key (zone_id, target_at, issued_at),
  check (adjusted_at is not null or risk = base_risk)
);

create view public.latest_forecasts with (security_invoker = true) as
select distinct on (zone_id, target_at) *
from public.forecasts
order by zone_id, target_at, issued_at desc;

create table public.explanations (
  zone_id text primary key references public.zones (id),
  reason text not null,
  action text not null,
  why_changed text,
  created_at timestamptz not null default now()
);

create table public.district_reports (
  id bigint generated always as identity primary key,
  kind text not null check (kind in ('weekly', 'current')),
  period_start timestamptz not null,
  period_end timestamptz not null,
  stats jsonb not null,    -- 코드가 집계한 값
  content jsonb,           -- AI가 쓴 글. AI가 실패하면 비어 있고 집계표만 보여 준다
  has_virtual boolean not null default false,
  created_at timestamptz not null default now(),
  check (period_start < period_end)
);
create unique index district_reports_one_weekly on public.district_reports (period_start) where kind = 'weekly';

-- 같은 계정이 30분 안에 같은 동·같은 냄새를 다시 제보하면 세기만 바꾼다.
create function public.submit_report(
  p_user_id uuid, p_zone_id text, p_smell text, p_strength smallint, p_is_virtual boolean default false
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
    insert into public.reports (user_id, zone_id, smell, strength, is_virtual)
    values (p_user_id, p_zone_id, p_smell, p_strength, p_is_virtual) returning * into r;
  end if;
  return r;
end $$;

-- 최근 30분에 그 동에서 제보한 서로 다른 사람 수. 같은 계정이나 같은 집은 1명이다.
create function public.count_reporters(p_zone_id text)
returns table (people bigint, has_virtual boolean)
language sql stable set search_path = '' as $$
  select count(distinct coalesce(p.household_key, p.id::text)), coalesce(bool_or(r.is_virtual), false)
  from public.reports r join public.profiles p on p.id = r.user_id
  where r.zone_id = p_zone_id and r.created_at > now() - interval '30 minutes'
$$;

-- 접근 권한: 브라우저용 역할(anon, authenticated)은 모두 막고 백엔드만 연다
alter table public.zones enable row level security;
alter table public.profiles enable row level security;
alter table public.reports enable row level security;
alter table public.wind_observations enable row level security;
alter table public.forecasts enable row level security;
alter table public.explanations enable row level security;
alter table public.district_reports enable row level security;

revoke all on public.zones, public.profiles, public.reports, public.wind_observations, public.forecasts,
  public.latest_forecasts, public.explanations, public.district_reports from anon, authenticated;
grant select, insert, update, delete on public.zones, public.profiles, public.reports, public.wind_observations,
  public.forecasts, public.explanations, public.district_reports to service_role;
grant select on public.latest_forecasts to service_role;

revoke execute on function public.submit_report(uuid, text, text, smallint, boolean), public.count_reporters(text)
  from public, anon, authenticated;
grant execute on function public.submit_report(uuid, text, text, smallint, boolean), public.count_reporters(text)
  to service_role;

insert into public.zones (id, name, gu) values
  ('27170101', '내당동', '서구'),
  ('27170102', '비산동', '서구'),
  ('27170103', '평리동', '서구'),
  ('27170104', '상리동', '서구'),
  ('27170105', '중리동', '서구'),
  ('27170106', '이현동', '서구'),
  ('27170107', '원대동1가', '서구'),
  ('27170108', '원대동2가', '서구'),
  ('27170109', '원대동3가', '서구'),
  ('27230103', '고성동1가', '북구'),
  ('27230104', '고성동2가', '북구'),
  ('27230105', '고성동3가', '북구'),
  ('27230106', '침산동', '북구'),
  ('27230107', '노원동1가', '북구'),
  ('27230108', '노원동2가', '북구'),
  ('27230109', '노원동3가', '북구'),
  ('27230117', '노곡동', '북구'),
  ('27230127', '매천동', '북구'),
  ('27230128', '팔달동', '북구'),
  ('27230129', '금호동', '북구'),
  ('27230130', '사수동', '북구');


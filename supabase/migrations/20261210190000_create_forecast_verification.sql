-- 예측 검증: 센서 측정값, 예보 칸별 채점, 검증 에이전트 결과.

-- 서구청 악취 센서 시간별 값(간이 측정, 참고용). 센서 이름은 사업장 이름이 들어 있어 저장하지 않고 번호만 둔다.
-- 출처: 대구광역시 서구청 대기정보시스템
create table public.sensor_obs (
  node text not null,
  observed_at timestamptz not null,
  item text not null check (item in ('NH₃', 'H₂S', 'TVOC')),
  value real not null,
  primary key (node, observed_at, item)
);

-- 예보 칸 하나(동 · 시각 · 발표 시각)를 센서 정답과 맞춘 결과. kind: live 운영 중, backtest 지난 날짜로 다시 예측
create table public.forecast_checks (
  zone_id text not null references public.zones (id),
  target_at timestamptz not null,
  issued_at timestamptz not null,
  kind text not null default 'live' check (kind in ('live', 'backtest')),
  lead_hours smallint not null check (lead_hours >= 0),
  risk smallint not null check (risk between 1 and 5),  -- 화면에 보인 예측 단계
  observed boolean not null,                            -- 그 동 센서 가운데 하나라도 냄새 의심(센서·물질별 상위 10% 초과)이었나
  persist boolean,                                      -- 발표 시각의 정답('그대로 예측' 기준과 비교용)
  wind_dir real,
  checked_at timestamptz not null default now(),
  primary key (zone_id, target_at, issued_at, kind)
);
create index forecast_checks_time on public.forecast_checks (kind, target_at desc);

-- 검증 에이전트가 한 번 돌 때마다 한 줄. metrics 는 코드가 계산, content 는 AI 글과 주장, meta 는 주장을 정답과 맞춘 결과
create table public.verification_runs (
  id bigint generated always as identity primary key,
  kind text not null check (kind in ('live', 'backtest')),
  period_start timestamptz not null,
  period_end timestamptz not null,
  metrics jsonb not null,
  content jsonb,
  meta jsonb,
  created_at timestamptz not null default now()
);
create index verification_runs_time on public.verification_runs (kind, created_at desc);

alter table public.sensor_obs enable row level security;
alter table public.forecast_checks enable row level security;
alter table public.verification_runs enable row level security;
revoke all on public.sensor_obs, public.forecast_checks, public.verification_runs from anon, authenticated;
grant select, insert, update, delete on public.sensor_obs, public.forecast_checks, public.verification_runs to service_role;

-- 구청 담당자가 「시뮬레이션」 화면에서 「저장하기」로 남긴 시뮬레이션 기록(POST /api/officer/sims).
-- wind: 바람(직접 고른 풍향·풍속 또는 예보 바람), scenario: 배출원별 조업 시간·배출량과 새로 놓은 배출원,
-- result: 시각마다 동별 단계(변경 전·후). 가정 결과다. 사업장 이름과 주민 정보는 담지 않는다.
create table public.sim_runs (
  id bigint generated always as identity primary key,
  officer_id uuid references public.officers (id) on delete set null,
  wind jsonb not null,
  scenario jsonb not null,
  result jsonb not null,
  created_at timestamptz not null default now()
);
create index sim_runs_time on public.sim_runs (created_at desc);

alter table public.sim_runs enable row level security;
revoke all on public.sim_runs from anon, authenticated;
grant select, insert, update, delete on public.sim_runs to service_role;

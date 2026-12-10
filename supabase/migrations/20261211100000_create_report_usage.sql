-- 구청 담당자가 숨길 리포트를 쓴 기록: 리포트 작성(make), 글 복사(copy), 주간 리포트 열람(weekly).
-- 숨길 관리자 화면(admin-usage.html)이 횟수를 센다. 리포트 내용과 주민 정보는 담지 않는다.
create table public.report_usage (
  id bigint generated always as identity primary key,
  officer_id uuid references public.officers (id) on delete set null,
  kind text not null check (kind in ('make', 'copy', 'weekly')),
  created_at timestamptz not null default now()
);
create index report_usage_time on public.report_usage (created_at desc);

alter table public.report_usage enable row level security;
revoke all on public.report_usage from anon, authenticated;
grant select, insert, update, delete on public.report_usage to service_role;

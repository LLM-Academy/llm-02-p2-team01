-- 내 숨길 출석 도장(screens/mypage.html, backend/points.py). 주민이 "출석 도장 찍기"를 누른 날(한국 시간)만 담는다.
-- 포인트는 따로 저장하지 않고 출석한 날과 예보에 반영된 제보(reports.status = 'applied')로 서버가 계산한다.
-- 그래서 거짓 제보로 바뀌면 보상이 저절로 빠지고, 탈퇴하면 계정과 함께 지워진다(on delete cascade). 지우는 자료는 없다.
create table public.attendance (
  user_id uuid not null references public.profiles (id) on delete cascade,
  day date not null,  -- 한국 시간 날짜
  created_at timestamptz not null default now(),
  primary key (user_id, day)
);

alter table public.attendance enable row level security;
revoke all on public.attendance from anon, authenticated;
grant select, insert, delete on public.attendance to service_role;

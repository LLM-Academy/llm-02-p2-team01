-- 구청 담당자 명단. 계정은 scripts/create_officer.py 로 만들고, 그만두면 지우지 않고 active 를 false 로 바꾼다.
-- 담당자인지는 이 표에 active 인 줄이 있는지로 본다(backend/officers.py). profiles.role 은 주민과 구분하는 용도로 그대로 둔다.
create table public.officers (
  id uuid primary key references public.profiles (id) on delete cascade,
  login_id text not null unique check (login_id ~ '^[a-z0-9_]{3,30}$'),
  name text check (name <> ''),
  department text check (department <> ''),
  active boolean not null default true,
  created_at timestamptz not null default now()
);

-- 이미 만든 담당자 계정을 옮긴다. 이름과 부서는 비워 두고 나중에 채운다.
insert into public.officers (id, login_id)
select p.id, split_part(u.email, '@', 1)
from public.profiles p join auth.users u on u.id = p.id
where p.role = 'officer';

alter table public.officers enable row level security;
revoke all on public.officers from anon, authenticated;
grant select, insert, update, delete on public.officers to service_role;

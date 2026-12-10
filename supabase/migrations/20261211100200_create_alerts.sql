-- 주민 악취 알림(screens/alerts.html, backend/alerts.py).
-- 장소는 주소 없이 동 코드만 담는다. 건강 정보는 받지 않는다. 설정 모양 검사는 서버(AlertSettings)가 한다.
create table public.alert_settings (
  user_id uuid primary key references public.profiles (id) on delete cascade,
  settings jsonb not null check (pg_column_size(settings) <= 4000),
  updated_at timestamptz not null default now()
);

-- 브라우저 웹 푸시 구독. 기기(브라우저)마다 한 줄
create table public.push_subscriptions (
  id bigint generated always as identity primary key,
  user_id uuid not null references public.profiles (id) on delete cascade,
  endpoint text not null unique check (char_length(endpoint) <= 1000),
  p256dh text not null,
  auth text not null,
  created_at timestamptz not null default now()
);
create index push_subscriptions_user on public.push_subscriptions (user_id);

-- 카카오톡 나에게 보내기 토큰. 서버 비밀값으로 암호화한 글만 담는다
create table public.kakao_tokens (
  user_id uuid primary key references public.profiles (id) on delete cascade,
  token text not null,
  updated_at timestamptz not null default now()
);

-- 보낸 알림 기록: 같은 알림을 다시 보내지 않고 하루 최대 횟수를 지키는 데 쓴다. 문구는 남기지 않는다
create table public.alert_log (
  id bigint generated always as identity primary key,
  user_id uuid not null references public.profiles (id) on delete cascade,
  zone_id text not null references public.zones (id),
  kind text not null check (kind in ('before', 'clear', 'daily', 'neigh')),
  channel text not null check (channel in ('browser', 'kakao')),
  sent_at timestamptz not null default now()
);
create index alert_log_user_time on public.alert_log (user_id, sent_at desc);

alter table public.alert_settings enable row level security;
alter table public.push_subscriptions enable row level security;
alter table public.kakao_tokens enable row level security;
alter table public.alert_log enable row level security;
revoke all on public.alert_settings, public.push_subscriptions, public.kakao_tokens, public.alert_log from anon, authenticated;
grant select, insert, update, delete on public.alert_settings, public.push_subscriptions, public.kakao_tokens, public.alert_log to service_role;

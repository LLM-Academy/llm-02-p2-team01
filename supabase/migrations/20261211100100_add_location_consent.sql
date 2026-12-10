-- 위치정보 수집·이용 동의 기록: 동의한 약관 판(backend/residents.py CONSENT_VERSION)과 동의한 때.
-- 가입할 때 남기고, 기록이 없거나 약관 판이 바뀐 주민에게는 화면이 한 번 묻는다(prototype/auth.js).
alter table public.profiles
  add column location_consent_version text check (char_length(location_consent_version) <= 20),
  add column location_consent_at timestamptz;

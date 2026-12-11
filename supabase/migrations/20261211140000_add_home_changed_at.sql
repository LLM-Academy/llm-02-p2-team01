-- 집 주소를 마지막으로 바꾼 때. 30일에 한 번만 바꾸게 하는 데 쓴다(backend/residents.py HOME_LOCK).
-- 처음 넣은 주소는 세지 않으므로 비어 있다. 이미 가입한 주민도 비어 있어 한 번은 바로 바꿀 수 있다.
alter table public.profiles add column home_changed_at timestamptz;

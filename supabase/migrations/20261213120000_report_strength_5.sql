-- 제보 세기를 지도 예보와 같은 1~5단계로 바꾼다(1 거의 없음 · 2 약함 · 3 보통 · 4 짙음 · 5 매우 짙음).
-- 예전 세기(1 약함 · 2 보통 · 3 강함)는 예전에 올리던 예보 단계(2·3·4)와 같은 값으로 옮긴다. 지워지는 자료는 없다
alter table public.reports drop constraint reports_strength_check;
update public.reports set strength = strength + 1;
alter table public.reports add constraint reports_strength_check check (strength between 1 and 5);

-- 제보 규칙과 접근 권한 시험. 끝에서 모두 되돌리므로 자료가 남지 않는다.
-- 틀리면 오류가 나고, 모두 맞으면 오류 없이 끝난다.
begin;

insert into auth.users (id) select ('00000000-0000-4000-8000-00000000000' || n)::uuid from generate_series(1, 4) n;
insert into public.profiles (id, household_key) values
  ('00000000-0000-4000-8000-000000000001', 'test-home-a'),
  ('00000000-0000-4000-8000-000000000002', 'test-home-a'),
  ('00000000-0000-4000-8000-000000000003', null),
  ('00000000-0000-4000-8000-000000000004', null);

set local role service_role;
do $$
declare
  u1 uuid := '00000000-0000-4000-8000-000000000001';
  u2 uuid := '00000000-0000-4000-8000-000000000002';
  u3 uuid := '00000000-0000-4000-8000-000000000003';
  u4 uuid := '00000000-0000-4000-8000-000000000004';
  z text := '27170640';
  other_zone text := '27170610';
  base bigint;
  a public.reports;
  b public.reports;
begin
  assert (select count(*) from public.zones where active and service) = 22, '예보 동은 행정동 22곳';
  assert (select count(*) from public.zones where active and not service) = 27, '이웃 동 27곳은 예보 보기만';
  assert (select count(*) from public.zones where not active) = 21, '옛 법정동 21줄은 지난 기록 때문에 남김';
  select people into base from public.count_reporters(z);

  a := public.submit_report(u1, z, 'ironing', 1::smallint, true);
  b := public.submit_report(u1, z, 'ironing', 3::smallint, true);
  assert a.id = b.id and b.strength = 3, '같은 동·같은 냄새는 세기만 바뀜';
  b := public.submit_report(u1, z, 'ironing', 5::smallint, true);
  assert b.strength = 5, '세기는 지도 예보와 같은 1~5단계';

  b := public.submit_report(u1, z, 'sewage', 2::smallint, true);
  assert a.id <> b.id, '다른 냄새는 따로 저장';
  assert (select people from public.count_reporters(z)) = base + 1, '다른 냄새를 제보해도 1명';

  perform public.submit_report(u2, z, 'ironing', 2::smallint, true);
  assert (select people from public.count_reporters(z)) = base + 1, '같은 집은 1명';

  perform public.submit_report(u3, z, 'ironing', 2::smallint, true);
  perform public.submit_report(u4, z, 'ironing', 2::smallint, true);
  assert (select people from public.count_reporters(z)) = base + 3, '서로 다른 집 3곳은 3명';
  assert (select has_virtual from public.count_reporters(z)), '가상 제보 표시';

  b := public.submit_report(u1, other_zone, 'ironing', 2::smallint, true);
  assert b.id <> a.id, '다른 동은 따로 저장';

  update public.reports set created_at = now() - interval '30 minutes' where user_id in (u1, u2, u3, u4) and zone_id = z;
  assert (select people from public.count_reporters(z)) = base, '30분이 지나면 세지 않음';
  b := public.submit_report(u1, z, 'ironing', 2::smallint, true);
  assert b.id <> a.id, '30분 뒤에는 새 제보';

  insert into public.forecasts (zone_id, target_at, issued_at, base_risk, risk) values
    (z, '2000-01-01 12:00+09', '2000-01-01 06:00+09', 2, 2),
    (z, '2000-01-01 12:00+09', '2000-01-01 09:00+09', 4, 4);
  assert (select risk from public.latest_forecasts where zone_id = z and target_at = '2000-01-01 12:00+09') = 4, '가장 새 예보';

  begin
    update public.forecasts set risk = 5 where target_at = '2000-01-01 12:00+09';
    assert false, '반영 시각 없이 위험도를 바꿀 수 없어야 함';
  exception when check_violation then null;
  end;
end $$;
reset role;

do $$
declare
  r text;
  t text;
begin
  foreach r in array array['anon', 'authenticated'] loop
    foreach t in array array['zones', 'profiles', 'reports', 'wind_observations', 'forecasts', 'latest_forecasts',
                             'explanations', 'district_reports'] loop
      assert not has_table_privilege(r, 'public.' || t, 'select, insert, update, delete'), r || ' 는 ' || t || ' 접근 불가';
    end loop;
    assert not has_function_privilege(r, 'public.submit_report(uuid,text,text,smallint,boolean)', 'execute'), r || ' 는 제보 함수 실행 불가';
    assert not has_function_privilege(r, 'public.count_reporters(text)', 'execute'), r || ' 는 집계 함수 실행 불가';
  end loop;
end $$;

delete from auth.users where id = '00000000-0000-4000-8000-000000000001';
do $$ begin
  assert not exists (select 1 from public.reports where user_id = '00000000-0000-4000-8000-000000000001'), '탈퇴하면 제보도 삭제';
end $$;

rollback;

-- 예측 검증(/api/cron/verify)을 Supabase 가 매시 7분에 부른다.
-- GitHub Actions 예약 실행(.github/workflows/verify.yml)은 늦거나 빠져서 이틀에 두 번만 돌았다(2026-12-11~12).
-- 그래서 예보 새로 만들기·센서 받기·채점이 멈춰 있었다. GitHub 쪽은 예비로 그대로 둔다(같은 시각에 두 번 불려도 채점은 겹치지 않는다).
-- 비밀 값(CRON_SECRET)은 이 파일에 쓰지 않는다. 배포 전에 Supabase Vault 에 'cron_secret' 이름으로 넣어 둔다.
-- 없으면 서버가 401 로 거절할 뿐 다른 것은 바뀌지 않는다.
create extension if not exists pg_cron with schema pg_catalog;
create extension if not exists pg_net with schema extensions;

select cron.unschedule('soomgil-verify') where exists (select 1 from cron.job where jobname = 'soomgil-verify');
select cron.schedule(
  'soomgil-verify',
  '7 * * * *',
  $$
  select net.http_get(
    url := 'https://soomgil-daegu.vercel.app/api/cron/verify',
    headers := jsonb_build_object('Authorization', 'Bearer ' || (select decrypted_secret from vault.decrypted_secrets where name = 'cron_secret')),
    timeout_milliseconds := 280000
  );
  $$
);

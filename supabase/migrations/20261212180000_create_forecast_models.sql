-- 매일 다시 학습한 악취 예측 모델(.github/workflows/train.yml → scripts/upload_model.py).
-- 서버(backend/forecast.py load_model)는 가장 최근 줄을 쓰고, 없으면 저장소의 backend/forecast_model.json 을 쓴다.
-- model: forecast_model.json 과 같은 내용(나무 목록, 1~5단계 절대 확률 경계, 동 입력값). 사업장 이름은 없다.
create table public.forecast_models (
  id bigint generated always as identity primary key,
  trained_at timestamptz not null default now(),
  period_start date not null,   -- 학습 자료 첫날
  period_end date not null,     -- 학습 자료 마지막 날
  test_auc jsonb not null,      -- 시험 결과(마지막 2달)
  model jsonb not null
);
create index forecast_models_trained on public.forecast_models (trained_at desc);

-- 서버(비밀 키)만 읽고 쓴다. 공개 키로는 읽을 수 없다
alter table public.forecast_models enable row level security;
revoke all on public.forecast_models from anon, authenticated;

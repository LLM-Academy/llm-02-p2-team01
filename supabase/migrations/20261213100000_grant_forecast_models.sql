-- 서버(비밀 키)가 forecast_models 를 읽고 쓸 수 있게 한다.
-- 표를 만들 때 권한을 주지 않아 서버는 DB 모델을 못 읽고(파일 모델로 대신함) 매일 학습은 모델을 올리지 못했다
grant select, insert on public.forecast_models to service_role;
grant usage, select on sequence public.forecast_models_id_seq to service_role;

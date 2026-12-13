-- 매일 학습(scripts/upload_model.py)이 모델을 올린 뒤 7일 지난 모델을 지운다. 지울 권한이 빠져 있어 학습 작업이 실패로 끝났다
grant delete on public.forecast_models to service_role;

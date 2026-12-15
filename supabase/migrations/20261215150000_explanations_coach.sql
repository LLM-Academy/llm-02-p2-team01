-- 생활 코치가 동마다 쓴 AI 안내 글(backend/coach.py). {"facts": 글을 쓸 때 본 예보 요약, "now", "tip"}
-- 같은 동 사람들이 같이 보고, 예보 요약이 바뀌면 새로 쓴다. 사람에 대한 정보는 담지 않는다.
alter table public.explanations add column coach jsonb;

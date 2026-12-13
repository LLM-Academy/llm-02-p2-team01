-- 제보를 예보에 반영하지 않은 이유의 종류. 숨길 관리자의 "반영 안 함"(dismissed)과 제보 확인 에이전트가 걸러 낸 제보(filtered)에 쓴다.
-- 구청 리포트에는 이 종류별 건수만 보낸다. 자유 글(handle_note, ai_reason)은 제보 내용이 섞일 수 있어 구청에 보내지 않는다.
-- below_need 기준(같은 동 30분 안 3명)에 못 미침 · data_mismatch 바람 방향·센서 값과 맞지 않음
-- duplicate 같은 사람·같은 집의 중복 제보 · unrelated 악취와 관계없는 내용 · other 기타(확인 불가)
alter table public.reports
  add column reason_code text check (reason_code in ('below_need', 'data_mismatch', 'duplicate', 'unrelated', 'other'));

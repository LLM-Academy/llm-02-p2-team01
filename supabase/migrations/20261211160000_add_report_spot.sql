-- 제보 위치를 약 100m 단위(소수 셋째 자리)로 줄여 남긴다. 예보에 반영된 제보의 자리만 지도에 색으로 보여 준다.
-- 예전 제보와 위치 없이 보낸 제보는 비어 있다. 정확한 좌표와 주소는 전과 같이 저장하지 않는다.
alter table public.reports
  add column spot_lat numeric(6, 3),
  add column spot_lon numeric(7, 3);

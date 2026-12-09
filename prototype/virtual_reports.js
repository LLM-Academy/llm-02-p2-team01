// 가상 제보 — 관리자 화면 시험용이다. 실제 주민 제보가 아니다.
// 실제 제보는 백엔드(API·DB)가 정해진 뒤 연결한다. 그때 이 파일은 지운다.
// 개인정보 규칙: 제보 위치는 남기지 않고 동 단위와 시각만 둔다.
//
// 한 줄 = 제보 묶음 하나(같은 동에서 30분 안에 들어온 같은 냄새 제보).
//   slot      지난 기록(data.js timeline 의 obs.label)과 같은 글자. 이 시각의 예측과 나란히 놓는다.
//   firstAt   첫 제보가 들어온 시각
//   metAt     서로 다른 사람이 minPeople 명이 된 시각(기준을 못 채우면 없음)
//   appliedAt 예측을 고친 시각(기준을 채운 묶음만)
// 상태는 사람이 바꾸지 않는다. 받음 → 기준 확인 → 예측 반영(또는 표시만) 순서로 규칙에 따라 정해진다.
window.SUMGIL_VIRTUAL_REPORTS = {
  virtual: true,
  note: "가상 제보 8묶음 — 화면 시험용으로 손으로 적은 값",
  // 가정값: 제보 세기를 예측 단계와 견주려고 붙인 숫자(약함 2 · 보통 3 · 강함 4). 적중률 계산 방법이 정해지면 바꾼다.
  strengthLevel: { "약함": 2, "보통": 3, "강함": 4 },
  // 같은 동에서 30분 안에 서로 다른 3명 이상이면 예측에 반영한다(docs/06 의 제보 반영 기준).
  minPeople: 3,
  reports: [
    { slot: "11/8 19시", zone: "비산동", type: "타는 냄새", strength: "강함", people: 4, firstAt: "19:02", metAt: "19:14", appliedAt: "19:15" },
    { slot: "11/8 20시", zone: "평리동", type: "약품 냄새", strength: "보통", people: 3, firstAt: "20:21", metAt: "20:43", appliedAt: "20:44" },
    { slot: "11/8 20시", zone: "이현동", type: "하수구 냄새", strength: "강함", people: 2, firstAt: "20:35" },
    { slot: "11/8 22시", zone: "상리동", type: "음식물 썩는 냄새", strength: "강함", people: 3, firstAt: "22:05", metAt: "22:27", appliedAt: "22:28" },
    { slot: "11/9 0시", zone: "내당동", type: "타는 냄새", strength: "약함", people: 1, firstAt: "00:12" },
    { slot: "11/9 4시", zone: "평리동", type: "약품 냄새", strength: "강함", people: 5, firstAt: "04:03", metAt: "04:11", appliedAt: "04:12" },
    { slot: "11/9 5시", zone: "침산동", type: "하수구 냄새", strength: "보통", people: 1, firstAt: "05:40" },
    { slot: "11/9 7시", zone: "비산동", type: "약품 냄새", strength: "보통", people: 3, firstAt: "07:08", metAt: "07:31", appliedAt: "07:32" },
  ],
};

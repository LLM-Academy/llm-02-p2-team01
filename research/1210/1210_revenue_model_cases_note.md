# 숨길 수익 모델 사례 조사

작성일: 2026-12-10
대상 서비스: 숨길 (대구 서구 악취 대응 AI 에이전트)

## 핵심 결론

주민에게 직접 받는 구독료로는 수입이 거의 나지 않는다. 비슷한 서비스는 **돈을 내는 쪽(구청·배출 사업장·데이터를 쓰는 기업)과 쓰는 쪽(주민)을 나누고, 주민용은 무료로 둔다.**

---

## 1. 구청·공공기관에 시스템을 파는 모델 (B2G)

국내 악취 관제 시장은 이 방식이 중심이다.

| 사례 | 내용 | 출처 |
|---|---|---|
| 포항시 (2026.3) | 지능형 악취정보 수집·분석 플랫폼 구축 및 센서모듈 교체 용역, 추정금액 1억 5천만 원 입찰 | [나라장터 공고](https://www.g2b.go.kr/pn/pnp/pnpe/UntyAtchFile/downloadFile.do?bidPbancNo=R26BK01413198&bidPbancOrd=000&fileSeq=2&fileType=&prcmBsneSeCd=03) |
| 양산시 | 도비 5억 원 포함 10억 원으로 악취통합관제센터 구축 | [영진기술 보도 인용](http://youngjintech.com/20?bmode=view&idx=13210555&q=YToxOntzOjEyOiJrZXl3b3JkX3R5cGUiO3M6MzoiYWxsIjt9&t=board) |
| 인천시 (2023) | 악취 저감사업 11개, 총 130억 원 (IoT 기반 관제 17억 원 포함) | [인천in](https://www.incheonin.com/news/articleView.html?idxno=94257) |
| 인천 서구청 | 에이스엔 장비 44대 구매, 통합관제센터 개소 1년 만에 악취 민원 25% 감소 | [뉴스웍스](https://www.newsworks.co.kr/news/articleView.html?idxno=484455) |
| 환경부·한국환경공단 | 전국 악취통합관리시스템 구축 추진, 대구 서구청도 관련 절차 진행 | [경북일보](https://www.kyongbuk.co.kr/news/articleView.html?idxno=4050466) |

**주의:** 포항 공고는 악취검사기관 지정, 소프트웨어사업자 신고, 중소기업 확인서를 입찰 자격으로 요구했다. 학생 팀이 바로 입찰하기는 어렵다. 센서·검사기관 업체와 손잡거나 구청과 시범사업(PoC)부터 하는 쪽이 현실적이다.

## 2. 배출 사업장에 구독형 SaaS로 파는 모델 (B2B)

**Envirosuite (호주)**
- 하수처리장, 매립지, 광산 등에 악취 모니터링·예측 소프트웨어를 구독형(SaaS)으로 판매한다. 하수처리장 1곳 기준 연 약 10만 호주달러이고, 센서 설치비는 별도다. ([Envirosuite](https://envirosuite.com/solutions/odour))
- 수입의 88.9%가 구독료·유지보수 같은 반복 수입이다(FY24). ([독립전문가 보고서](https://asx.api.markitdigital.com/asx-research/1.0/file/2924-02962837-2A1605646))
- 악취 소프트웨어 회사 Odotech를 흡수했다. 2025년에 Ideagen이 인수했다. ([Ideagen](https://www.ideagen.com/company/news/ideagen-completes-acquisition-of-environmental--intelligence-company-envirosuite))
- 사업장이 사는 이유는 민원과 규제를 줄이기 위해서다.
- 숨길 적용: 염색산단 입주 업체용 "악취 사전경보·자가 점검" 기능.

## 3. 데이터·예측을 API로 파는 모델 (B2B2C)

**BreezoMeter (이스라엘)**
- 공기질·꽃가루 예측 데이터를 API 라이선스로 판매했다. 2021년 연 매출 약 900만 달러. ([Latka](https://getlatka.com/companies/breezometer))
- 고객: AstraZeneca, Bosch, Dyson, L'Oréal 등. ([BusinessWire](https://www.businesswire.com/news/home/20210628005474/en/BreezoMeter-Closes-%2430-Million-Series-C-to-Bring-Street-Level-Environmental-Intelligence-to-Consumers-Through-Cars-IoT-Devices-and-Other-Connected-Experiences))
- 2022년 Google이 2억 2,500만 달러에 인수했다. ([Globes](https://en.globes.co.il/en/article-google-launches-applications-based-on-breezometer-acquisition-1001456420))

**Plume Labs (AccuWeather 인수)**
- 호출량과 예측 기간에 따른 기업용 API 구독을 판매하고, 비영리·학술 단체에는 무료로 제공한다. ([Plume Labs](https://plumelabs.com/forecast-api/))

**한계:** 데이터를 쓰는 기업이 많아야 성립한다. 한 동네의 악취 예보만으로는 시장이 좁다.

## 4. 보조금·재단 지원 (수익보다는 운영비)

| 사례 | 내용 | 출처 |
|---|---|---|
| Smell Pittsburgh (카네기멜론대) | 무료 앱. Heinz Endowments 재단 지원으로 개발, 제보를 카운티 보건국에 전달 | [CMU](https://www.cmu.edu/news/stories/archives/2017/june/smell-something-say-something.html) |
| Allegheny 공동 모니터링 | EPA 약 50만 달러 지원 프로젝트와 연계 | [GASP](https://www.gasp-pgh.org/monitoring) |
| OdourCollect (스페인) | 무료 앱. NEOTEC에서 32만 5천 유로 지원받아 전문화 | [Science for Change](https://scienceforchange.eu/noticias/science-for-change-recibe-financiacion-para-profesionalizar-odourcollect) |

숨길처럼 제보를 점검 근거로 연결하는 구조와 가장 비슷한 사례다. 주민 앱은 무료로 두고, 수익은 다른 곳에서 만든다.

---

## 숨길 적용안 (제안)

| 순서 | 수입원 | 내용 |
|---|---|---|
| 1 | 구청 구독·시범사업비 | 야간 당직 카드, 점검 순위, 월간 리포트를 연 구독으로 판매. 기획안 SOM(연 약 1억 원, 서구청 1곳)과 맞는 구간 |
| 2 | 산단 입주 업체 구독 | 악취 위험 시간 사전경보와 자가 점검 리포트 (Envirosuite 방식) |
| 3 | 지원사업·공모전 | 환경부, 대구시, 지역 재단의 시민참여·환경 데이터 사업 |
| 4 | 데이터·API 제공 | 지도, 부동산, 공기청정기 업체 등에 예보 API 판매. 지역이 늘어난 뒤의 장기 옵션 |
| - | 주민 앱 | 무료 유지. 가입자가 많아야 제보 데이터가 쌓이고, 그 데이터가 1번 판매의 근거가 됨 |

## 유의사항

1. **이해충돌:** 업체에 판매하는 모델에서는 "제보가 업체를 겨냥한다"는 문제가 생길 수 있다. 구청용과 업체용 데이터를 분리하고, 업체에는 공개 가능한 수준만 제공하는 원칙이 필요하다.
2. **비용:** 기획안은 "무료 서버·무료 API만 사용"으로 정해져 있다. 실제로 팔려면 운영비와 센서 보정 비용이 생긴다. 발표에서는 "연 얼마"보다 "구청이 이미 쓰는 관제 사업비 대비 얼마"로 설명하는 편이 설득력이 있다. 위 사례의 규모(1.5억~10억 원)를 참고할 수 있다.
3. **추정의 한계:** 적용안의 순서와 가격 감각은 사례에서 추정한 것이다. 서구청의 실제 예산은 확인하지 못했다.

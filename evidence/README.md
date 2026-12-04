# 실험 근거 (evidence/)

보고서에 쓰는 실험 결과만 모아 둔 폴더예요. 원본 결과(`results/`, 약 630 MB)는 저장소에 올리지 않고,
`python experiments/collect_evidence.py` 로 여기에 필요한 파일만 복사해요 (약 4.6 MB). 이 README 는 스크립트가 지우지 않아요.

각 실행 폴더에는 다음 파일이 들어 있어요.

| 파일 | 내용 |
|---|---|
| `summary.json` | 조건별 위반 수, 판정(종류·원인·근거), 서버 이름 |
| `report.txt` | 사람이 읽는 리포트 전체 (증거·경합 SQL 포함) |
| `rounds.csv` | 회차별 결과 (깨진 불변식, 관찰값 — 주문 수·남은 재고 등) |
| `scenario.yaml` | 그 실행에 실제로 쓴 시나리오 (같은 실험을 다시 돌릴 때) |

## 실험 목록

| 실험 | 폴더 | 무엇을 보였나 | 코드 버전 (태그) |
|---|---|---|---|
| 1~3 원인 판정 | `exp1-3_verdicts/` | 결함을 심은 8개 버전의 판정이 미리 정한 답과 8/8 일치. exp1(쿼리 기록 끔)과 exp2(켬)의 위반 수가 같음 | `exp1-3-verdicts` |
| 4 재현율 | `exp4_repro/` | 동시 요청을 2·5개로 줄여도 0/30 또는 30/30, 판정 그대로 | `exp4-repro` |
| 5 기존 도구 비교 | `exp5_baselines/` | JUnit 동시성 테스트는 synchronized 결함(V2·V3·P2)을 30/30 통과시킴, k6 는 재고 100에 301건 판매를 합격 처리 | `exp5-6` |
| 6 도착 간격 | `exp6_jitter/` | 요청을 흩으면 재현율이 떨어짐 (요청 2개·0~500ms 에서 20~30%) | `exp5-6` |
| 7 잠금 헤더 없이 | `exp7_no_headers/` | 앱의 잠금 기록 없이 DB 쿼리 기록만으로 8/8 | `exp7-no-headers` |
| 8 AI 시나리오 | `exp8_ai_scenarios/` | AI 가 쓴 시나리오로도 판정 8/8, 결제 키를 안 지워 생긴 빈 검사 1건 → '검사 무효' 판정 추가 | `exp8-ai` |
| 9-1 AI 시나리오 반복 | `exp9_ai_repeat/` | 같은 규칙으로 10번 생성, 10/10 첫 시도 통과, 핵심 불변식 매번 같음, 판정 20/20 | `exp9-ai-repeat` |
| A1 Shopizer | `a1_shopizer/a1-main2/` | 실제 오픈소스 쇼핑몰에서 재고 1개에 10건 판매 (동시 30/30), 판정 '막는 장치 없음' | `a1-shopizer` |
| A1-보강 | `a1_shopizer/a1-cart-first/` | 담아 두고 나중에 결제하면 한 명씩도 10건·재고 −9, 판정 '로직 오류' | `a1-cart-first` |
| AI 수정안 | `a1_shopizer/ai_fix_first/`, `a1_shopizer/a1-aifix-*/` | AI 수정안(조건부 UPDATE)을 적용한 Shopizer 로 두 시나리오 모두 0/30 | `ai-fix` |
| 9-2 AI 수정안 반복 | `exp9b_fix_repeat/` | 수정안 3번 생성, 3/3 첫 시도에 적용·빌드·재검증 통과 | `exp9-ai-repeat` |
| 10 잘못된 수정 (Shopizer) | `exp10_sync_fix/` | 실무형 수정(재고 검사 + 트랜잭션 + 결제 API synchronized)을 넣으면 두 시나리오 모두 C1·C2 0/30, C3만 30/30 (회차당 3건 = 서버 수), 판정 '서버 안에서만 막는 잠금'. 재검증이 '빌드는 되지만 결함이 남은 수정'을 거부하는 사례 | `exp10-sync-fix` |
| 12 점검 3 과 로직 결함 | `exp12_check3/` | 한 명씩 보내도 깨지는 결함(L1)이 있는 앱에서, 이전 방식은 점검 3 실패를 AI 에게 되돌려 AI 가 처음 재고를 10 으로 바꾸고 규칙을 느슨하게 고침 → L1 의 로직 결함을 놓침(C1 0/3, no_guard). 새 방식은 사람에게 물어 원래 규칙을 유지 → logic 3/3/3 | `exp12-check3` |
| 11 LLM 오류 주입 | `exp11_fault_injection/` | 잘못된 시나리오 6종(문법 오류·처음부터 거짓·너무 빡빡함·항상 참·헐렁함 + 실험 8 의 실제 초기화 누락)과 잘못된 patch 4종을 넣음. 시나리오는 점검 1~4 와 '검사 무효'가, patch 는 적용·빌드·재검증이 각각 거름. 검증 없이 썼다면 항상 참·헐렁함은 V2 결함을 놓치고(pass), 너무 빡빡함은 정상 버전을 위반으로 오판 | `exp11-fault-injection` |
| 공개 코드 (cibertec) | `oss_cibertec/` | 공개 저장소의 synchronized 재고 차감 함수를 고치지 않고 검사. C1·C2 0/30, C3만 30/30 (회차당 3건). HTTP 입구·판매 기록 표·DB 초기화·nginx 는 실험용으로 추가했고 실제 경로인 메시지 큐는 시험하지 않음. 실습용으로 보이는 저장소 1개라 흔한 결함이라는 근거는 아님. 원본 코드는 라이선스 표시가 없어 올리지 않음. `requests.csv` 와 C3 1회차 쿼리 기록 포함 | 태그 없음 |
| 추가 실험 E1~E5 | `pre_review/` | 재고 2·5·10개 재검사에서 Shopizer AI 수정안 1개 위반, 힌트 없는 AI 수정안 1대 합격·3대 위반 0/60, 2×2·서버 2·4대·READ COMMITTED, k6 + SQL 비교, AI 판독. 자세히는 폴더 README | 태그 없음 |

AI 기록 폴더(`ai_log/`, `ai_fix_first/`, `ai_log-*`)에는 AI 에 보낸 요청문(`prompt.txt`), AI 답 원문(`ai-answer-*.json`),
자동 점검 결과(`checks-*.json`), patch, 토큰 사용량(`usage.json`)이 있어요.

## 대표 쿼리 기록 (`sql_log_samples/`)

보고서의 '증거' 예시로 쓰는 DB 쿼리 기록 원본 3개예요 (전체 614 MB 중).

| 파일 | 장면 |
|---|---|
| `V2_sync_C3_r01.csv` | synchronized, 서버 3대 — 서로 다른 서버가 재고를 함께 읽고 각자 씀 |
| `V4_sync_in_tx_C2_r01.csv` | 트랜잭션 안 synchronized, 서버 1대 — 잠금이 커밋 전에 풀려 다음 요청이 옛 값을 읽음 |
| `shopizer_checkout_C2_r01.csv` | Shopizer 동시 결제 — 재고 표를 JOIN 으로 함께 읽고 각자 UPDATE |

## 넣지 않은 것

- `requests.csv`(요청별 원자료, 14 MB)와 `sql_log/` 전체(614 MB)
- 스모크(중간 시험) 실행
- `a1-main`: Shopizer 첫 본 실행. 서버 3대에서 주문 번호가 순서대로 늘지 않아 시나리오가 주문을 덜 셌다. 집계를 고친 뒤 다시 돌린 것이 `a1-main2`
- 도구 버그(공백 차이, patch 경로)로 실패한 AI 수정안 시도 2개

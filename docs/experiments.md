# 실험 결과와 재현 방법

[README로 돌아가기](../README.md)

## 결과 요약

자세한 결과와 원자료는 [`evidence/`](../evidence/README.md) 에 있다.

| 실험 | 결과 |
|---|---|
| 판정 규칙 작동 확인 (직접 만든 8개 버전: 결함 6, 정상 2) | 미리 정한 답과 **8/8** 일치. 직접 만든 결함이므로 판정 정확도는 아니다 |
| 기존 방법 비교 | 한 프로세스 안에서 돌린 JUnit 동시성 테스트는 synchronized 결함 3개를 **30/30 통과**시킴. 응답 실패율만 합격 기준으로 둔 k6 부하 테스트는 재고 100개에 **301건 판매**를 합격 처리 작은 앱에서 k6 에 SQL 채점을 붙이면 결과가 InvariScale 과 **같았다** (추가 실험 E2) |
| 앱 정보 없이 판정 | 앱의 잠금 기록 없이 DB 쿼리 기록만으로 같은 8개 버전의 미리 정한 답과 **8/8** 일치 |
| 도착 간격 | 요청을 같은 순간에 보내면 매번 재현. 요청 2개를 흩으면 재현율이 떨어짐: 0~200ms 에서 synchronized 16/30·잠금 없음 1/30, 0~500ms 에서 6/30·9/30 (간격별 발생률로 일반화할 수 없음) |
| AI 시나리오 작성 | 규칙 한 줄로 만든 시나리오로 판정 8/8, 10번 반복 10/10 |
| **실제 오픈소스 쇼핑몰 (Shopizer)** | 재고 1개에 10건 판매 재현. 로직 결함(결제 시점 재고 확인 없음)과 동시성 결함(잠금 없는 재고 차감)이 함께 있다. 바로 결제는 동시성, 담아 두고 결제는 로직 결함으로 판정됨. 한 시나리오에 섞인 두 결함을 나누지는 못한다 |
| AI 수정안 + 재검증 | AI 가 제안한 수정(조건부 UPDATE)을 적용한 Shopizer 로 다시 돌려 **위반 0**, 3번 반복 3/3. 요청문이 synchronized 를 금지하고 조건부 UPDATE 를 예로 들었다. **재고 2·5·10개로 다시 검사하니 3개 중 1개(반복 1번)가 동시 요청에서 10/10 위반** (추가 실험 E3) |
| CI | GitHub Actions 에서 결함 코드 PR 은 실패, 정상 코드 PR 은 통과 |
| 추가 실험 (12-03~04) | 힌트 없이 받은 AI 수정안 60개 중 1대 합격·3대 위반 **0개**. 순차·3대 조건에서만 드러나는 결함 확인, 서버 2·4대에서 synchronized 판매 2·4건. [`evidence/pre_review/`](../evidence/pre_review/README.md) |

## 실험 다시 돌리기

각 실험은 스크립트와 태그로 다시 돌릴 수 있다 (태그 = 그 결과를 만든 코드 버전, [`evidence/README.md`](../evidence/README.md) 참고).

| 실험 | 실행 |
|---|---|
| 1~3 원인 판정 | `invariscale run scenarios/stock_oversell.yaml --app-env LOCK_MODE=<none·sync·static·sync_in_tx·cond>`<br>`invariscale run scenarios/duplicate_payment.yaml --app-env PAY_MODE=<none·sync·unique>` |
| 4 재현율 | `bash experiments/exp4_repro.sh` |
| 5 기존 도구 비교 | `bash experiments/exp5_baselines.sh` |
| 6 도착 간격 | `bash experiments/exp6_jitter.sh`, `bash experiments/exp6b_jitter_pair.sh` |
| 7 헤더 없이 판정 | `bash experiments/exp7_no_headers.sh` |
| 8 AI 시나리오 | `bash experiments/exp8_ai_scenarios.sh` |
| 9 AI 안정성 | `bash experiments/exp9_ai_repeat.sh`, `bash experiments/shopizer/exp9b_fix_repeat.sh` |
| A1 Shopizer | `cd experiments/shopizer && bash init.sh` 후 `invariscale run scenarios/shopizer_checkout.yaml` |
| AI 수정안 재검증 | `invariscale fix … --check "bash build_fix.sh"` 후 `bash verify_fix.sh` |
| 추가 실험 E1~E5 | `cd experiments/pre_review && bash run_queue.sh` ([설명](../experiments/pre_review/README.md)) |

## 실험용 앱

[`target-app/`](../target-app/) — Spring Boot + MySQL 쇼핑 앱. 같은 기능의 결함 버전을 환경 변수로 고른다.

| 변수 | 버전 | 내용 |
|---|---|---|
| `LOCK_MODE` | `none` / `sync` / `static` / `sync_in_tx` / `cond` / `nocheck` | 재고 주문: 잠금 없음 / synchronized / static synchronized / 트랜잭션 안 synchronized / 조건부 UPDATE(정상) / 재고 확인 누락(로직 결함) |
| `PAY_MODE` | `none` / `sync` / `unique` | 결제: 조회 후 저장 / synchronized / 유니크 제약(정상) |

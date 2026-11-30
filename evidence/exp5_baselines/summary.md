## A. JUnit 동시성 테스트 (서버 1대, 30번 반복)

| 버전 | 환경 | 결과 | 판정 | 첫 실패 메시지 |
|---|---|---|---|---|
| F1-cond | LOCK_MODE=cond | JUnit 실패 0/30 | 통과 |  |
| P1-none | PAY_MODE=none | JUnit 실패 30/30 | 실패 | java.lang.AssertionError: [결제 기록 수 (주문 1건)]  |
| P2-sync | PAY_MODE=sync | JUnit 실패 0/30 | 통과 |  |
| P3-unique | PAY_MODE=unique | JUnit 실패 0/30 | 통과 |  |
| V1-none | LOCK_MODE=none | JUnit 실패 30/30 | 실패 | java.lang.AssertionError: [성공 주문 수 (재고 1)]  |
| V2-sync | LOCK_MODE=sync | JUnit 실패 0/30 | 통과 |  |
| V3-static | LOCK_MODE=static | JUnit 실패 0/30 | 통과 |  |
| V4-sync_in_tx | LOCK_MODE=sync_in_tx | JUnit 실패 30/30 | 실패 | java.lang.AssertionError: [성공 주문 수 (재고 1)]  |

## B. k6 부하 테스트 (서버 3대, 10명 × 20초, 재고 100)

### k6-F1-cond
```
   ✓ checks.........................: 100.00% 30059 out of 30059
   ✓ http_req_failed................: 0.00%   0 out of 30059
     http_reqs......................: 30059   1426.209113/s
── k6 종료 코드: 0 (합격 기준 통과)
   처음 재고 100, 성공 주문 100, 남은 재고 0
   팔린 수 ≤ 100 : 지켜짐
   100 − 팔린 수 = 남은 재고 : 지켜짐
```

### k6-V2-sync
```
   ✓ checks.........................: 100.00% 23209 out of 23209
   ✓ http_req_failed................: 0.00%   0 out of 23209
     http_reqs......................: 23209   1159.858688/s
── k6 종료 코드: 0 (합격 기준 통과)
   처음 재고 100, 성공 주문 301, 남은 재고 0
   팔린 수 ≤ 100 : 위반
   100 − 팔린 수 = 남은 재고 : 위반 (차이 -201)
```

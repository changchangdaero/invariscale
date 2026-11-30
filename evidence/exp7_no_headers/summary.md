| 버전 | 미리 정한 답 | 헤더 없이 나온 판정 | 일치 | 근거 |
|---|---|---|---|---|
| V1-none | no_guard | no_guard | ✓ | DB 쿼리 기록: 경합 쌍 1345개 중 1261개에서 두 요청이 상대가 쓰기 전에 함께 읽음 (읽기를 막는 장치가 없다는 뜻) |
| V2-sync | local_lock | local_lock | ✓ | 서버 1대에서는 순차·동시 모두 통과, 여러 대에서만 위반 |
| V3-static | local_lock | local_lock | ✓ | 서버 1대에서는 순차·동시 모두 통과, 여러 대에서만 위반 |
| V4-sync_in_tx | early_release | early_release | ✓ | DB 쿼리 기록: 경합 쌍 102개 모두 앞 요청이 쓴 뒤·커밋하기 전에 다음 요청이 읽음, 함께 읽은 쌍은 0개 (읽기는 차례로 세워졌지만 커밋 전에 풀림) |
| F1-cond | pass | pass | ✓ | 모든 조건에서 불변식 통과 |
| P1-none | no_guard | no_guard | ✓ | DB 쿼리 기록: 경합 쌍 1324개 중 896개에서 두 요청이 상대가 쓰기 전에 함께 읽음 (읽기를 막는 장치가 없다는 뜻) |
| P2-sync | local_lock | local_lock | ✓ | 서버 1대에서는 순차·동시 모두 통과, 여러 대에서만 위반 |
| P3-unique | pass | pass | ✓ | 모든 조건에서 불변식 통과 |

일치: 8/8

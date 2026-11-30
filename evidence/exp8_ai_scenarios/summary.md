| 버전 | 정답 | AI 시나리오 위반 C1/C2/C3 | AI 판정 | 수작업 위반 C1/C2/C3 | 일치 |
|---|---|---|---|---|---|
| V1-none | no_guard | 0/30/30 | no_guard | 0/30/30 | ✓ |
| V2-sync | local_lock | 0/0/30 | local_lock | 0/0/30 | ✓ |
| V3-static | local_lock | 0/0/30 | local_lock | 0/0/30 | ✓ |
| V4-sync_in_tx | early_release | 0/30/30 | early_release | 0/30/30 | ✓ |
| F1-cond | pass | 0/0/0 | pass | 0/0/0 | ✓ |
| P1-none | no_guard | 0/30/30 | no_guard | 0/30/30 | ✓ |
| P2-sync | local_lock | 0/0/30 | local_lock | 0/0/30 | ✓ |
| P3-unique | pass | 0/0/0 | pass | 0/0/0 | ✓ |

판정 일치: 8/8

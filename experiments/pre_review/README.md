# 추가 실험 (2026-12-03~04): 교수님 검토 전 확인

예상을 [`PLAN.md`](PLAN.md)에 **실행 전에** 적고 실행했다. `PLAN.sha256`은 실행 전에 남긴 해시다(`sha256sum -c` 로 확인).
결과 요약과 원자료는 [`evidence/pre_review/`](../../evidence/pre_review/README.md)에 있다.

## 파일
| 파일·폴더 | 역할 |
|---|---|
| `mini/` | 힌트를 줄 주석을 일부러 뺀 작은 주문 앱(Spring Boot). AI 에게 그대로 보여 주므로 정답 힌트가 될 설명을 넣지 않았다 |
| `variants/<버전>/` | `mini/` 위에 덮어쓰는 결함·대조군 소스 (none, sync, sync_in_tx, cond, sync_plus_cond, nocheck, memseq) |
| `db/`, `docker-compose.yml`, `invariscale.toml` | 앱 N대 + nginx + MySQL. 격리 수준은 `ISOLATION` 으로 바꾼다 |
| `scenarios/` | 재고 1개(`stock1`), 주문 번호 중복(`order_no`). 순차·동시 × 1대·3대와 동시·2대·4대 |
| `common.py` | 이미지 빌드, invariscale 실행, 결과 읽기. 실행 중에는 Windows 절전을 막는다 |
| `e1.py` | 2×2 조건, 서버 2·4대, READ COMMITTED |
| `e2.py` | k6 로 요청을 보내고 SQL 로 채점하는 비교 방법 (InvariScale 을 쓰지 않음) |
| `e3.py` | Shopizer AI 수정안 4개를 재고 2·5·10개로 재검사 (`experiments/shopizer/.src` 필요) |
| `e4_gen.py`, `e4_run.py` | 힌트 없는 요청으로 AI 수정안 60개를 받고(OpenAI API 키 필요), 빌드해 네 조건에서 판정 |
| `e5.py` | 정적 규칙(글자 검색)과 AI 코드 판독을 E1 결과와 비교 |
| `run_queue.sh` | E4 → E1 → E5 → E2 → E3 을 하나씩 실행. 끝난 단계는 건너뛰고, 실패하면 멈춘다 |

## 실행
```bash
cd experiments/pre_review
bash run_queue.sh        # 전체 약 3시간 반 (CPU 16, Docker 메모리 8GB 에서)
```
Docker 에 메모리 8GB 이상이 필요하다. E3 은 먼저 `experiments/shopizer` 의 준비(`init.sh`, Shopizer 소스)가 되어 있어야 한다.
E4 의 AI 답은 매번 달라지므로, 같은 결과를 보려면 `evidence/pre_review/e4/answers/` 를 `results/e4/gen/` 에 복사한 뒤 `e4_run.py` 만 돌린다.

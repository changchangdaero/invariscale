# InvariScale

**서버 1대에서는 멀쩡한데, 서버 여러 대에서만 터지는 동시성 결함을 배포 전에 재현하고, 원인 후보를 알려 주는 도구.**

재고가 1개인데 두 사람의 구매가 모두 승인되는 문제처럼, 요청이 동시에 몰릴 때만 업무 규칙이 깨지는 결함이 있다.
특히 `synchronized` 처럼 서버 안에서만 통하는 잠금은 서버 1대 테스트에서는 완벽하게 막히다가
운영(서버 여러 대)에서만 뚫린다. InvariScale 은 같은 요청을 세 조건으로 보내 이 차이를 드러내고,
어느 조건에서부터 깨졌는지와 DB 쿼리 기록으로 원인 후보를 좁힌다.

```
시나리오  재고 초과 판매    규칙 3개    상황 3개 × 30회
──────────────────────────────────────────────────────────────
  상황              위반       결과
  한 명씩 · 1대     0 / 30     ✓ 통과
  동시 · 1대        0 / 30     ✓ 통과
  동시 · 3대        30 / 30    ✕ 위반
──────────────────────────────────────────────────────────────
✕ 판정: 위반

의심 원인    서버 안에서만 막는 잠금 (서버마다 각자 잠금)
             → 서버 1대는 정상, 서버 3대에서만 위반
깨진 규칙    초과 판매 없음 (성공 주문 ≤ 초기 재고 1)
             그 회차 결과: 남은 재고 0 · 성공 주문 수 3

증거 (동시 · 3대, 1회차)
  app-3  21:36:57.380   재고 읽음
  app-1  21:36:57.380   재고 읽음                   ← 끼어듦 (app-3 커밋 전)
  app-3  21:36:57.381   주문 저장 · 재고 변경 · 커밋
  app-1  21:36:57.382   주문 저장 · 재고 변경 · 커밋

고치는 방향  잠금을 DB나 공용 저장소(조건부 UPDATE, 유니크 제약, SELECT … FOR UPDATE, 분산 잠금)로
종료 코드    1   (CI에 붙이면 배포 차단)
```

## 어떻게 동작하나

같은 요청을 세 조건으로 보낸다. 조건 사이에는 **동시 여부와 서버 수**를 바꾸고, DB·연결 풀 총량·요청 수는 고정한다. 단, 준비 단계(`request.prepare`)가 있는 시나리오는 준비 순서도 달라진다: C1 은 사람마다 준비와 본 요청을 이어서 하고, C2·C3 는 모두 준비한 뒤 본 요청을 보낸다. 순서를 맞추려면 `request.prepare_all_first` 를 쓴다 (Shopizer "담아 두고 나중에 결제").

| 조건 | 보내는 방식 | 서버 수 |
|---|---|---|
| C1 한 명씩 · 1대 | 요청을 하나씩 차례로 | 1대 |
| C2 동시 · 1대 | 요청 10개를 같은 순간에 (장벽에서 함께 출발) | 1대 |
| C3 동시 · 3대 | 요청 10개를 같은 순간에, nginx 가 3대에 나눠 보냄 | 3대 |

매 회차 시작 전에 초기 상태를 만들고(`setup` SQL), 요청이 모두 끝나면 **응답이 아니라 DB 에 남은 상태로**
업무 규칙(불변식 SQL)을 채점한다. 조건마다 30회 반복한다.

### 판정 규칙

| 처음 깨진 조건 | 추가 단서 (DB 쿼리 기록) | 의심 원인 |
|---|---|---|
| 없음 | — | 미재현 (위반 확률 상한 약 11%, 30회 기준) |
| 없음 | 어떤 조건에서 요청이 한 번도 성공하지 않음 | 검사 무효 (시나리오를 고쳐야 함) |
| 없음 | 정상 거절이 아닌 실패(5xx·인증·연결 오류 등)가 있음 | 검사 무효 (동시 요청이 줄어 검사가 성립하지 않음) |
| C1 | — | 동시성과 무관한 로직 오류 |
| C2 | 두 요청이 같은 표를 사실상 동시에 읽은 경합 쌍이 있음 | 막는 장치 없음 |
| C2 | 동시에 읽은 쌍은 없는데 경합이 남 | 잠금이 커밋 전에 풀림 |
| C3 만 | — | 서버 안에서만 막는 잠금 (synchronized 등) |

경합은 MySQL 쿼리 기록(`general_log`)에서 "두 트랜잭션이 상대가 커밋하기 전에 같은 표를 읽고, 둘 다 그 표에 쓴" 쌍으로 찾는다.
앱에 계측 코드를 넣지 않아도 된다.

## 결과 요약

자세한 결과와 원자료는 [`evidence/`](evidence/README.md) 에 있다.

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
| 추가 실험 (12-03~04) | 힌트 없이 받은 AI 수정안 60개 중 1대 합격·3대 위반 **0개**. 순차·3대 조건에서만 드러나는 결함 확인, 서버 2·4대에서 synchronized 판매 2·4건. [`evidence/pre_review/`](evidence/pre_review/README.md) |

## 설치

필요한 것: Python 3.11 이상, Docker (Docker Desktop), Git

```bash
git clone https://github.com/changchangdaero/invariscale.git
cd invariscale
pip install -e .
invariscale --help
```

`invariscale new`, `invariscale fix`(AI 사용)를 쓰려면 OpenAI API 키를 저장소 폴더의 `.env` 에 넣는다 (`.env` 는 저장소에 올라가지 않는다).

```
OPENAI_API_KEY=sk-...
```

## 사용법

### 시연용 한 줄 — `invariscale demo`

규칙 한 문장만 입력하면 AI 시나리오 작성 → 자동 점검 → 세 조건 검사까지 한 번에 돌린다 (실험용 앱, 약 3분).

```bash
invariscale demo                       # 규칙을 물어봄 (Enter = 기본 규칙)
invariscale demo "재고보다 많이 팔리면 안 된다" --version ok   # 정상 버전으로
```

`--version`: `sync`(서버 안 잠금, 기본) · `none`(막는 장치 없음) · `early`(잠금이 일찍 풀림) · `ok`(DB가 막음, 정상) · `bug`(재고 확인 누락 → 사람 확인 화면)

### 검사하기 — `invariscale run`

```bash
# 실험용 앱의 synchronized 버전으로 재고 시나리오 검사
invariscale run scenarios/stock_oversell.yaml --app-env LOCK_MODE=sync
```

| 옵션 | 뜻 |
|---|---|
| `--app-env K=V` | 대상 앱에 넘길 환경 변수 (실험용 앱의 결함 버전 고르기 등) |
| `--repeat N` | 조건마다 반복 횟수 (기본: 시나리오 값, 보통 30) |
| `--concurrency N` | 회차당 동시 요청 수 |
| `--jitter MS` | 요청마다 0~MS 밀리초 무작위로 늦게 보냄 (도착 간격 실험) |
| `--only C2,C3` | 일부 조건만 |
| `--no-sql-log` | DB 쿼리 기록 끄기 (경합 증거 없이 판정만) |
| `--out DIR` | 결과 폴더 (기본 `results/<시나리오>-<시각>`) |
| `--verbose` / `--json` | 회차별 로그와 긴 리포트 / 요약 JSON 만 (CI 용) |

결과 폴더에는 `report.txt`(긴 리포트), `summary.json`, `rounds.csv`, `requests.csv`, `sql_log/`(위반 회차의 쿼리 기록), `scenario.yaml` 이 남는다.

**종료 코드**: 0 통과 · 1 위반 발견 · 2 실행 환경 오류(Docker 등) · 3 시나리오 오류·검사 무효

### 시나리오 만들기 — `invariscale new`

규칙 한 줄을 넣으면 AI 가 시나리오를 쓰고, 자동 점검 4개를 통과한 것만 저장한다.

```bash
invariscale new --rule "재고보다 많이 팔리면 안 된다" --api "POST /orders" --body '{"productId": 1}'
```

1. 검사용 환경(서버 1대)을 띄워 DB 표 구조와 예시 데이터를 읽고, 예시 요청을 한 번 보내 실행된 SQL 을 기록한다 (앱 코드는 AI 에 보내지 않는다)
2. AI 가 초기 상태·불변식·관찰값을 쓴다 (실험 조건은 도구가 정한다)
3. 자동 점검: ① SQL 이 실행됨 ② 처음 상태에서 규칙이 참 ③ 한 명씩 보내면 참(너무 빡빡하지 않음) ④ 쓰기 SQL 을 한 번 더 실행해 '두 번 처리된 상태'를 만들면 거짓(너무 헐렁하지 않음). 떨어지면 이유를 붙여 다시 쓰게 한다. 단 ③ 이 떨어지면 '규칙이 빡빡한지, 앱에 로직 결함이 있는지' 도구가 가를 수 없으므로 AI 에게 되돌리지 않고 사람에게 묻는다 (점검은 정상이라고 믿는 버전에서 돌린다)
4. AI 가 짐작한 것(assumptions)을 보여 주고 저장할지 묻는다

### 고칠 곳 찾기 — `invariscale fix`

검사 결과와 앱 소스를 AI 에 주고, 고칠 위치와 수정안(patch)을 받는다.

```bash
invariscale fix results/<결과 폴더> --source <앱 소스 폴더> --check "<빌드 명령>"
```

경합한 표 → 엔티티 → 그 값을 바꾸는 서비스·컨트롤러·저장소를 찾아 AI 에 보낸다.
patch 가 소스에 적용되는지, `--check` 명령(빌드)이 성공하는지 확인하고, 실패하면 이유를 붙여 다시 받는다.
**최종 판정은 고친 앱으로 같은 시나리오를 다시 돌려서 한다.**

## 시나리오 파일

```yaml
name: 재고 초과 판매
rule: 재고보다 많이 팔리면 안 된다
request:
  method: POST
  path: /orders
  body: {"productId": 1}
concurrency: 10          # 회차당 요청 수
repeat: 30               # 조건당 회차 수
warmup_rounds: 5         # 기록하지 않는 예열
pool_total: 30           # 조건 간 고정할 DB 연결 풀 총량 (서버당 = 총량 / 서버 수)
expected_rejections: [409]   # 정상 거절로 볼 응답 코드. 그 밖의 실패가 있으면 '검사 무효' (안 적으면 4xx 중 401/403/404/405/415 를 뺀 나머지)
setup:                   # 매 회차 시작 전 초기 상태
  - DELETE FROM orders WHERE product_id = 1
  - UPDATE stock SET qty = 1 WHERE product_id = 1
invariants:              # 1 이면 지켜짐
  - name: 초과 판매 없음 (성공 주문 ≤ 초기 재고 1)
    sql: SELECT COUNT(*) <= 1 FROM orders WHERE product_id = 1 AND status = 'COMPLETED'
observe:                 # 리포트에 보여 줄 값
  - name: 남은 재고
    sql: SELECT qty FROM stock WHERE product_id = 1
labels:                  # 증거 화면에서 표 이름 대신 쓸 말
  stock: 재고
  orders: 주문
conditions:
  - {id: C1, label: "한 명씩 · 1대", servers: 1, concurrent: false}
  - {id: C2, label: "동시 · 1대", servers: 1, concurrent: true}
  - {id: C3, label: "동시 · 3대", servers: 3, concurrent: true}
```

요청 전에 사람마다 준비 단계가 필요한 앱(예: 장바구니를 만든 뒤 결제)은 `request.prepare` 로 적는다.
예시는 [`experiments/shopizer/scenarios/shopizer_checkout.yaml`](experiments/shopizer/scenarios/shopizer_checkout.yaml).

## 다른 앱에 붙이기

대상 앱은 **Docker Compose 로 앱 N대 + nginx + MySQL 을 띄울 수 있어야** 한다. 앱 코드는 고치지 않는다.
프로젝트 폴더에 `invariscale.toml` 을 두면 기본값 대신 그 설정을 쓴다.

```toml
[app]
compose_file  = "docker-compose.yml"
project_name  = "myshop"
service       = "app"                # 서버 수를 늘릴 서비스
port          = 28080                # 요청을 받을 nginx 포트
health_path   = "/actuator/health"
ready_mode    = "container_health"   # health 응답에 서버 이름이 없는 앱
keep_db       = true                 # 초기 데이터 준비가 오래 걸리는 앱은 조건 사이에 DB 유지

[db]
host = "127.0.0.1"
port = 23306
database = "SHOP"
user = "shop"
password = "shop"
```

실제 예: [`experiments/shopizer/`](experiments/shopizer/) (Shopizer 3.2, 공식 Docker 이미지).

## CI 에 붙이기

[`.github/workflows/invariscale.yml`](.github/workflows/invariscale.yml) — PR 마다 앱 이미지를 빌드하고 `invariscale run` 을 돌린다.
위반이면 종료 코드 1 로 검사가 실패하고, 리포트가 Actions 실행 화면의 Summary 에 남는다.

## 실험 다시 돌리기

각 실험은 스크립트와 태그로 다시 돌릴 수 있다 (태그 = 그 결과를 만든 코드 버전, [`evidence/README.md`](evidence/README.md) 참고).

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
| 추가 실험 E1~E5 | `cd experiments/pre_review && bash run_queue.sh` ([설명](experiments/pre_review/README.md)) |

## 실험용 앱

[`target-app/`](target-app/) — Spring Boot + MySQL 쇼핑 앱. 같은 기능의 결함 버전을 환경 변수로 고른다.

| 변수 | 버전 | 내용 |
|---|---|---|
| `LOCK_MODE` | `none` / `sync` / `static` / `sync_in_tx` / `cond` / `nocheck` | 재고 주문: 잠금 없음 / synchronized / static synchronized / 트랜잭션 안 synchronized / 조건부 UPDATE(정상) / 재고 확인 누락(로직 결함) |
| `PAY_MODE` | `none` / `sync` / `unique` | 결제: 조회 후 저장 / synchronized / 유니크 제약(정상) |

## 프로젝트 구조

```
src/invariscale/
  cli.py          명령 (run, new, fix)
  config.py       대상 앱 설정 (invariscale.toml)
  scenario.py     시나리오 읽기·검사
  verdict.py      판정 규칙
  engine/         환경 띄우기(stack), 동시 요청(sender), 채점(db), 경합 찾기(sqllog), 실행(runner)
  output/         터미널 화면, 리포트, 파일 저장, SQL → 말
  new/            AI 시나리오 작성 + 자동 점검
  fix/            AI 수정안 + 적용·빌드 확인
target-app/       실험용 앱
scenarios/        시나리오 (수작업본, AI 작성본, CI 용)
experiments/      실험 스크립트, Shopizer 환경
evidence/         보고서에 쓰는 실험 결과
```

## 한계

- **MySQL + Docker Compose** 로 띄울 수 있는 앱만 지원한다. 외부 시스템(다른 서비스, 결제 대행 등)이 얽힌 앱은 그 부분을 흉내 내야 한다.
- 경합 위치는 **테이블 단위**까지 찾는다. 행 단위·코드 위치는 `fix` 의 AI 제안에 맡기고, 재검증으로 확인한다.
- SQL 을 거치지 않는 경합(서버 메모리 캐시 등)은 쿼리 기록에 보이지 않는다.
- 위반이 안 나왔다고 결함이 없다는 뜻은 아니다. 30회 반복이면 위반 확률 상한이 약 11% 다.
- 재고 1개로만 검사하면 놓치는 결함이 있다 (추가 실험 E3). 순차 조건에서 깨지면 서버 수와 상관없이 "로직 오류"로 판정하므로, 서버마다 따로 둔 메모리 상태 결함을 잘못 부른다 (E1).
- AI 가 쓴 시나리오는 드물게 초기화를 빠뜨린다 (실험 8·9 에서 결제 시나리오 6번 중 1번). '검사 무효' 판정과 사람의 가정 확인으로 거른다.
- 요청으로 시작하지 않는 결함(스케줄러가 서버마다 도는 중복 실행 등)은 아직 다루지 않는다.

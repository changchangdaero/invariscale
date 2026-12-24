# 설치와 사용법

[README로 돌아가기](../README.md)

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
예시는 [`experiments/shopizer/scenarios/shopizer_checkout.yaml`](../experiments/shopizer/scenarios/shopizer_checkout.yaml).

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

실제 예: [`experiments/shopizer/`](../experiments/shopizer/) (Shopizer 3.2, 공식 Docker 이미지).

## CI 에 붙이기

[`.github/workflows/invariscale.yml`](../.github/workflows/invariscale.yml) — PR 마다 앱 이미지를 빌드하고 `invariscale run` 을 돌린다.
위반이면 종료 코드 1 로 검사가 실패하고, 리포트가 Actions 실행 화면의 Summary 에 남는다.

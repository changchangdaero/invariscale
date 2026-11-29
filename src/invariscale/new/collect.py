"""② 재료 수집 — AI 에게 줄 재료를 테스트 DB 와 예시 요청 1번에서 모은다.

모으는 것
    schema       DB 표마다 열 이름·타입·키 (information_schema 에서)
    samples      표마다 예시 행 몇 개 (AI 가 초기 상태를 정할 때 실제 값 모양을 보게)
    flow_sql     예시 요청 1번이 실행한 SQL 을 순서대로 (DB 쿼리 기록에서, 앱 서버의 연결만)
    write_sql    그중 쓰기 SQL (UPDATE/INSERT/DELETE) — 자동 점검 4(이중 처리 흉내)에 다시 쓴다
    flow_text    흐름 요약 (예: "stock 읽음 → orders 저장 → stock 변경 → 커밋")

왜 예시 요청을 실제로 보내나
    AI 에게 앱 코드를 통째로 주지 않아도, 이 요청이 어떤 표를 읽고 쓰는지는 SQL 기록으로 정확히 알 수 있다.
    코드 대신 '실제로 일어난 일'을 주는 것이라 AI 의 짐작이 줄어든다.

주의
    예시 요청은 검사용 DB 를 실제로 바꾼다 (예: 주문 1건 생성). 검사용 DB 는 매번 새로 띄우므로 문제없지만,
    운영 DB 에는 절대 연결하지 않는다 (config.py 의 DB 주소가 검사용 컨테이너를 가리킨다).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from invariscale.config import Config
from invariscale.engine import sqllog
from invariscale.engine.db import Db
from invariscale.engine.sender import send_round
from invariscale.output.humanize import write_phrase

SAMPLE_ROWS = 5          # 표마다 AI 에게 보여 줄 예시 행 수


@dataclass
class Materials:
    """AI 에게 줄 재료 묶음 (모듈 설명 참고)."""

    rule: str
    method: str
    path: str
    body: dict
    schema: dict[str, list[dict]] = field(default_factory=dict)     # 표 이름 → [{column, type, key, nullable}]
    samples: dict[str, list[dict]] = field(default_factory=dict)    # 표 이름 → 예시 행
    flow_sql: list[str] = field(default_factory=list)
    write_sql: list[str] = field(default_factory=list)
    flow_text: str = ""
    response: dict = field(default_factory=dict)                    # 예시 요청의 응답 {status, body}


def read_schema(db: Db) -> dict[str, list[dict]]:
    """현재 DB 의 표·열 목록. 키 종류(PRI = 기본키, UNI = 유일)도 같이 준다 — AI 가 중복 규칙을 이해하는 데 필요."""
    rows = db.rows("SELECT TABLE_NAME AS t, COLUMN_NAME AS c, COLUMN_TYPE AS type, COLUMN_KEY AS k, "
                   "IS_NULLABLE AS nullable, EXTRA AS extra FROM information_schema.COLUMNS "
                   "WHERE TABLE_SCHEMA = DATABASE() ORDER BY TABLE_NAME, ORDINAL_POSITION", "표 구조 읽기")
    schema: dict[str, list[dict]] = {}
    for r in rows:
        schema.setdefault(r["t"], []).append(
            {"column": r["c"], "type": r["type"], "key": r["k"] or "", "nullable": r["nullable"] == "YES",
             "extra": r["extra"] or ""})
    return schema


def read_samples(db: Db, tables: list[str]) -> dict[str, list[dict]]:
    """표마다 예시 행 몇 개. 날짜 등은 문자열로 바꿔 JSON 으로 보낼 수 있게 한다."""
    samples = {}
    for t in tables:
        rows = db.rows(f"SELECT * FROM `{t}` LIMIT {SAMPLE_ROWS}", f"{t} 예시 행 읽기")
        samples[t] = [{k: (v if isinstance(v, (int, float, str)) or v is None else str(v)) for k, v in r.items()}
                      for r in rows]
    return samples


def run_example(cfg: Config, root: Db, ip_names: dict[str, str], request: dict) -> tuple[list[str], dict]:
    """예시 요청 1번을 보내고, 앱이 실행한 SQL 을 순서대로 돌려준다.

    반환: (SQL 목록, 응답 {status, body})
    SET autocommit 같은 드라이버 설정문은 뺀다.
    """
    root.clear_log()                                     # 이 요청의 SQL 만 남기려고
    rec = send_round(cfg.target, request, 1, concurrent=False)[0]
    rows = root.fetch_log()
    sql = []
    for tx in sqllog.transactions(rows, ip_names):
        for _, s in tx["events"]:
            if not s.lower().startswith("set "):
                sql.append(" ".join(s.split()))
    return sql, {"status": rec["status"], "body": rec["body"]}


def flow_summary(sql: list[str]) -> str:
    """SQL 목록 → "stock 읽음 → orders 저장 → stock 변경 → 커밋" 같은 한 줄 요약."""
    steps = []
    for s in sql:
        low = s.lower()
        m = sqllog.READ.match(s)
        if m:
            steps.append(f"{m.group(1)} 읽음")
        elif low in ("commit", "rollback"):
            steps.append("커밋" if low == "commit" else "롤백")
        else:
            w = write_phrase(s, {})
            if w:
                steps.append(w)
    # 같은 단계가 연달아 나오면 한 번만
    out = [x for i, x in enumerate(steps) if i == 0 or x != steps[i - 1]]
    return " → ".join(out)


def collect(cfg: Config, db: Db, root: Db, ip_names: dict[str, str],
            rule: str, method: str, path: str, body: dict) -> Materials:
    """재료를 모두 모아 Materials 로 돌려준다. 환경(서버 1대)은 미리 떠 있어야 한다."""
    m = Materials(rule=rule, method=method, path=path, body=body)
    m.schema = read_schema(db)
    m.samples = read_samples(db, list(m.schema))          # 예시 요청 '전' 상태를 보여 준다
    m.flow_sql, m.response = run_example(cfg, root, ip_names, {"method": method, "path": path, "body": body})
    m.write_sql = [s for s in m.flow_sql if sqllog.WRITE.match(s)]
    m.flow_text = flow_summary(m.flow_sql)
    return m

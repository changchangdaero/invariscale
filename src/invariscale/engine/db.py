"""DB 에 직접 붙어서 초기화하고, 불변식으로 채점하고, DB 쿼리 기록을 읽는다.

왜 응답이 아니라 DB 를 보나
    "201 성공"이 몇 번 왔는지만 보면, 응답은 성공인데 저장이 안 된 경우나
    응답은 실패인데 저장은 된 경우를 놓친다. 규칙은 결국 DB 에 남은 상태로 지켜져야 하므로
    매 회차 끝에 불변식 SQL 을 DB 에 직접 물어본다.

연결 두 개를 쓰는 이유 (runner.py 에서 만든다)
    Db(cfg.db)       앱과 같은 계정. 초기화(setup), 불변식 채점, observe 에 쓴다.
    Db(cfg.db_root)  root 계정. mysql.general_log(모든 SQL 기록)를 비우고 읽는 데만 쓴다.
                     (일반 계정은 이 테이블을 비울 권한이 없다)

오류를 두 종류로 나누는 이유
    MySQL 오류 중 '접속이 안 됨'은 환경 문제(EnvError, 코드 2)이고,
    '없는 열 이름', 'SQL 문법 오류'는 시나리오 문제(ScenarioError, 코드 3)다.
    오류 번호로 구분한다.
"""
from __future__ import annotations

import pymysql

from invariscale.errors import EnvError, ScenarioError

# 접속 자체가 안 되는 경우의 MySQL 오류 번호
#   1045 계정/비밀번호 거부, 2003 서버에 연결할 수 없음, 2006 서버 연결 끊김, 2013 쿼리 중 연결 끊김
_CONNECTION_ERRORS = {1045, 2003, 2006, 2013}


def _classify(e: pymysql.MySQLError, where: str, sql: str | None = None):
    """pymysql 오류를 EnvError 또는 ScenarioError 로 바꿔 준다.

    where  사용자에게 보여 줄 위치 (예: "setup[2]", "invariants '초과 판매 없음'")
    sql    문제가 된 SQL (시나리오 오류일 때 같이 보여 줌)
    """
    code = e.args[0] if e.args else None
    if code in _CONNECTION_ERRORS:
        return EnvError(f"DB 접속 실패 ({where}): {e}")
    detail = f"\n    SQL: {sql}" if sql else ""
    return ScenarioError(f"{where} SQL 오류: {e.args[-1] if e.args else e}{detail}")


class Db:
    """pymysql 연결 하나를 감싼 클래스. autocommit 이라 문장마다 바로 반영된다."""

    def __init__(self, **conf):
        """conf 는 pymysql.connect 인자 (host, port, user, password, database)."""
        try:
            self.conn = pymysql.connect(autocommit=True, **conf)
        except pymysql.MySQLError as e:
            raise _classify(e, f"{conf.get('user')}@{conf.get('host')}:{conf.get('port')}") from e

    def close(self) -> None:
        self.conn.close()

    def execute_all(self, statements: list[str], where: str = "setup") -> None:
        """SQL 목록을 차례로 실행한다 (회차 초기화용). 몇 번째 문장에서 틀렸는지 오류에 담는다."""
        with self.conn.cursor() as cur:
            for i, sql in enumerate(statements):
                try:
                    cur.execute(sql)
                except pymysql.MySQLError as e:
                    raise _classify(e, f"{where}[{i}]", sql) from e

    def scalar(self, sql: str, where: str = "SQL"):
        """결과의 첫 행 첫 칸 값 하나를 돌려준다. 결과가 없으면 None."""
        with self.conn.cursor() as cur:
            try:
                cur.execute(sql)
            except pymysql.MySQLError as e:
                raise _classify(e, where, sql) from e
            row = cur.fetchone()
            return row[0] if row else None

    def rows(self, sql: str, where: str = "SQL") -> list[dict]:
        """결과 전체를 [{열 이름: 값}] 으로 돌려준다. invariscale new 가 표 구조·예시 데이터를 읽을 때 쓴다."""
        with self.conn.cursor(pymysql.cursors.DictCursor) as cur:
            try:
                cur.execute(sql)
            except pymysql.MySQLError as e:
                raise _classify(e, where, sql) from e
            return list(cur.fetchall())

    def check_invariants(self, invariants: list[dict]) -> list[tuple[str, bool]]:
        """불변식마다 [(이름, 통과 여부)]. SQL 결과가 1(참)이면 통과, 0/NULL 이면 위반.

        예) SELECT COUNT(*) <= 1 FROM orders WHERE status='COMPLETED'  → 1 이면 통과
        """
        return [(inv["name"], bool(self.scalar(inv["sql"], f"invariants '{inv['name']}'")))
                for inv in invariants]

    def observe(self, items: list[dict]) -> dict:
        """observe 항목 값을 {이름: 값} 으로. 판정에는 안 쓰고 리포트에 같이 보여 준다."""
        return {it["name"]: self.scalar(it["sql"], f"observe '{it['name']}'") for it in items}

    # ── DB 쿼리 기록 (root 연결에서만 사용) ─────────────────────────────

    def clear_log(self) -> None:
        """mysql.general_log 를 비운다. 회차 시작 직전에 불러 '이번 회차의 SQL 만' 남게 한다."""
        with self.conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE mysql.general_log")

    def fetch_log(self) -> list[tuple]:
        """지금까지 쌓인 SQL 기록을 [(시각, 연결 번호, 접속 주소, SQL)] 로 돌려준다.

        command_type='Query' 만 고른다 (접속/종료 같은 기록은 빼고 실제 실행된 SQL 만).
        argument 는 BLOB 라서 utf8mb4 로 바꿔야 한글 등이 깨지지 않는다.
        같은 시각이면 연결 번호 순으로 정렬해 결과가 매번 같은 순서로 나오게 한다.
        """
        with self.conn.cursor() as cur:
            cur.execute("SELECT event_time, thread_id, user_host, CONVERT(argument USING utf8mb4) "
                        "FROM mysql.general_log WHERE command_type = 'Query' ORDER BY event_time, thread_id")
            return list(cur.fetchall())

"""DB를 직접 조회해 초기화하고, 불변식으로 채점한다. 응답이 아니라 저장된 결과로 판정한다."""
import pymysql


class Db:
    def __init__(self, **conf):
        self.conn = pymysql.connect(autocommit=True, **conf)

    def close(self):
        self.conn.close()

    def execute_all(self, statements):
        with self.conn.cursor() as cur:
            for sql in statements:
                cur.execute(sql)

    def scalar(self, sql):
        with self.conn.cursor() as cur:
            cur.execute(sql)
            row = cur.fetchone()
            return row[0] if row else None

    def check_invariants(self, invariants):
        """[(이름, 통과 여부)] — 결과가 1이면 통과"""
        return [(inv["name"], bool(self.scalar(inv["sql"]))) for inv in invariants]

    def observe(self, items):
        return {it["name"]: self.scalar(it["sql"]) for it in items}

    # --- DB 쿼리 로그 (root 연결에서만 사용) ---
    def clear_log(self):
        with self.conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE mysql.general_log")

    def fetch_log(self):
        """(시각, 연결 번호, 접속 주소, SQL) — 실행된 쿼리만"""
        with self.conn.cursor() as cur:
            cur.execute("SELECT event_time, thread_id, user_host, CONVERT(argument USING utf8mb4) "
                        "FROM mysql.general_log WHERE command_type = 'Query' ORDER BY event_time, thread_id")
            return list(cur.fetchall())

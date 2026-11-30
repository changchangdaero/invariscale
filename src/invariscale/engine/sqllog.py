"""DB 쿼리 기록(mysql.general_log)에서 경합 지점을 찾는다.

무엇을 찾나
    "두 트랜잭션이 같은 테이블을 읽었고, 각자 상대가 커밋하기 전에 읽었으며, 둘 다 그 테이블에 썼다"
    이런 트랜잭션 쌍을 찾는다.
    갱신 손실(읽고-고치고-쓰기)과 확인 후 실행(없으면 저장) 경합이 모두 이 모양으로 나타난다.

    예) 재고 1개, 서버 두 대
        app-1  SELECT qty FROM stock  (1을 읽음)
        app-3  SELECT qty FROM stock  (app-1 이 아직 커밋 전이라 1을 읽음)  ← 끼어듦
        app-1  UPDATE stock ...; INSERT orders ...; COMMIT
        app-3  UPDATE stock ...; INSERT orders ...; COMMIT      → 둘 다 판매 성공

처리 순서
    1) transactions(): 연결(thread_id)별로 SQL 을 모은 뒤, commit/rollback 이 나올 때마다 끊어서
       트랜잭션 단위로 묶는다. 트랜잭션마다 테이블별 '처음 읽은 시각', '처음 쓴 시각', '커밋 시각'을 기록한다.
    2) races(): 모든 트랜잭션 쌍을 비교해 위 조건에 맞는 쌍을 고른다.
    3) timeline(): 리포트에 보여 줄 수 있게 한 쌍의 SQL 을 시간 순으로 합친다.

한계 (리포트와 보고서에 그대로 밝힌다)
    - 테이블 단위로 본다. 같은 테이블의 다른 행을 건드려도 경합으로 잡힐 수 있다.
    - SQL 을 거치지 않는 경합(서버 메모리 캐시 등)은 보이지 않는다.
    - 읽은 '값'은 기록에 없다. SQL 문장과 시각만 있다.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import timezone

# 표 이름: `표`, 스키마.표 (예: SALESMANAGER.PRODUCT) 모두 마지막 이름만 잡는다
_NAME = r"`?(?:\w+`?\.`?)?(\w+)`?"
# SELECT ... FROM <테이블>  — 처음 나오는 FROM 뒤 테이블 (흐름 요약 문구용)
READ = re.compile(r"^\s*select\b.*?\bfrom\s+" + _NAME, re.I | re.S)
# SELECT 안의 FROM·JOIN 뒤 테이블 전부. 실제 앱(JPA)은 한 SELECT 에서 여러 표를 JOIN 으로 함께 읽는다.
# 예) select … from PRODUCT p left outer join PRODUCT_AVAILABILITY a … → product, product_availability
_READ_ALL = re.compile(r"\b(?:from|join)\s+" + _NAME, re.I)
# UPDATE <테이블> / INSERT INTO <테이블> / DELETE FROM <테이블> — 쓴 테이블
WRITE = re.compile(r"^\s*(?:update\s+" + _NAME + r"|insert\s+into\s+" + _NAME + r"|delete\s+from\s+" + _NAME + r")",
                   re.I)


def read_tables(sql: str) -> list[str]:
    """SELECT 문이 읽은 표 이름들 (소문자, 나온 순서, 중복 없음). SELECT 가 아니면 빈 목록.

    처음 FROM 뒤 표만 보면, JOIN 으로 함께 읽은 표(예: Shopizer 의 PRODUCT_AVAILABILITY)를 놓쳐
    '읽은 표'와 '쓴 표'가 맞지 않아 경합을 못 찾는다.
    """
    if not re.match(r"^\s*select\b", sql, re.I):
        return []
    out: list[str] = []
    for name in _READ_ALL.findall(sql):
        name = name.lower()
        if name not in out:
            out.append(name)
    return out
# general_log 의 user_host 예: "shop[shop] @  [172.20.0.4]" → 대괄호 안의 IP
IP = re.compile(r"\[(\d+\.\d+\.\d+\.\d+)\]")


def _us(dt) -> int:
    """MySQL 기록 시각 → epoch 마이크로초.

    MySQL 컨테이너는 UTC 로 기록하므로 UTC 로 해석한다.
    이렇게 해야 앱 서버가 헤더로 준 시각(X-Start-Us 등)과 같은 기준이 된다.
    """
    return int(dt.replace(tzinfo=timezone.utc).timestamp() * 1_000_000)


def transactions(rows: list[tuple], ip_names: dict[str, str]) -> list[dict]:
    """SQL 기록을 트랜잭션 단위로 묶는다.

    인자
        rows      db.fetch_log() 결과 [(시각, 연결 번호, 접속 주소, SQL)]
        ip_names  컨테이너 IP → "app-1"
    반환
        트랜잭션 목록. 하나의 모양:
        {"conn": 연결 번호, "server": "app-1",
         "events": [(시각us, SQL), …],
         "reads": {테이블: 처음 읽은 시각}, "writes": {테이블: 처음 쓴 시각},
         "commit": 커밋(또는 롤백) 시각 또는 None}
        읽기도 쓰기도 없는 트랜잭션(SET 문만 있는 것 등)은 뺀다.
    """
    by_thread = defaultdict(list)
    for t, tid, host, sql in rows:
        m = IP.search(host or "")
        # 앱 서버에서 온 연결만 본다. 실행기 자신의 연결(초기화·채점)은 IP 가 목록에 없어서 빠진다.
        if not m or m.group(1) not in ip_names:
            continue
        by_thread[tid].append((_us(t), ip_names[m.group(1)], sql.strip()))

    txns = []
    for tid, events in by_thread.items():
        cur = None
        for t, server, sql in events:
            if cur is None:
                cur = {"conn": tid, "server": server, "events": [], "reads": {}, "writes": {}, "commit": None}
            cur["events"].append((t, sql))
            for table in read_tables(sql):
                cur["reads"].setdefault(table, t)                    # 같은 테이블은 '처음' 읽은 시각만
            w = WRITE.match(sql)
            if w:
                cur["writes"].setdefault(next(g for g in w.groups() if g).lower(), t)
            if sql.lower() in ("commit", "rollback"):
                cur["commit"] = t
                txns.append(cur)
                cur = None                                           # 같은 연결의 다음 SQL 은 새 트랜잭션
        if cur:
            txns.append(cur)                                         # 커밋이 안 보인 채 끝난 트랜잭션
    return [x for x in txns if x["reads"] or x["writes"]]


def races(txns: list[dict]) -> list[tuple[dict, dict, str]]:
    """경합 쌍을 찾는다: 둘 다 상대 커밋 전에 같은 테이블을 읽고, 둘 다 그 테이블에 쓴 트랜잭션 쌍.

    반환
        [(트랜잭션 a, 트랜잭션 b, 테이블 이름)]
    커밋 시각을 알아야 '상대 커밋 전'을 판단할 수 있으므로, 커밋이 보인 트랜잭션만 비교한다.
    """
    found = []
    done = [x for x in txns if x["commit"]]
    for i in range(len(done)):
        for j in range(i + 1, len(done)):
            a, b = done[i], done[j]
            # 두 트랜잭션이 모두 읽고 모두 쓴 테이블
            for table in set(a["reads"]) & set(b["reads"]) & set(a["writes"]) & set(b["writes"]):
                # a 는 b 의 커밋 전에 읽었고, b 도 a 의 커밋 전에 읽었다 → 서로의 결과를 못 봤다
                if a["reads"][table] < b["commit"] and b["reads"][table] < a["commit"]:
                    found.append((a, b, table))
    return found


def timeline(a: dict, b: dict, width: int = 60) -> list[tuple[str, str, str, str]]:
    """경합 쌍의 SQL 을 시간 순으로 합쳐 리포트용 줄 목록을 만든다.

    반환
        [(시각 ms 문자열, "conn-번호", 서버, SQL 요약)]
        시각은 두 트랜잭션 중 먼저 시작한 쪽의 첫 SQL 을 0 으로 둔 밀리초.
        SQL 이 width 글자를 넘으면 잘라서 … 를 붙인다.
    """
    t0 = min(a["events"][0][0], b["events"][0][0])
    rows = []
    for x in (a, b):
        for t, sql in x["events"]:
            if sql.lower().startswith("set "):   # SET autocommit 등 드라이버가 보내는 설정문은 생략
                continue
            short = " ".join(sql.split())         # 줄바꿈·연속 공백을 한 칸으로
            rows.append((t, f"{(t - t0) / 1000:7.1f}", f"conn-{x['conn']}", x["server"],
                         short if len(short) <= width else short[:width - 1] + "…"))
    return [r[1:] for r in sorted(rows)]

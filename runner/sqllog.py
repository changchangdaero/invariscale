"""DB 쿼리 로그에서 경합 지점을 찾는다.

연결(thread_id)별로 SQL을 트랜잭션 단위(commit/rollback까지)로 묶은 뒤,
"두 트랜잭션이 같은 테이블을 읽었고, 각자 상대가 커밋하기 전에 읽었으며, 둘 다 그 테이블에 썼다"는
쌍을 찾는다. 갱신 손실과 확인 후 실행 경합이 모두 이 모양으로 나타난다.

한계: 테이블 단위로 본다(행 단위 아님). SQL을 거치지 않는 경합(메모리 캐시 등)은 보이지 않는다.
"""
import re
from collections import defaultdict
from datetime import timezone

READ = re.compile(r"^\s*select\b.*?\bfrom\s+`?(\w+)`?", re.I | re.S)
WRITE = re.compile(r"^\s*(?:update\s+`?(\w+)`?|insert\s+into\s+`?(\w+)`?|delete\s+from\s+`?(\w+)`?)", re.I)
IP = re.compile(r"\[(\d+\.\d+\.\d+\.\d+)\]")


def _us(dt):
    """MySQL 컨테이너 시각(UTC) → epoch 마이크로초. 앱 서버 시각과 같은 기준이 된다"""
    return int(dt.replace(tzinfo=timezone.utc).timestamp() * 1_000_000)


def transactions(rows, ip_names):
    by_thread = defaultdict(list)
    for t, tid, host, sql in rows:
        m = IP.search(host or "")
        if not m or m.group(1) not in ip_names:      # 앱 서버의 연결만 (실행기 자신의 연결 제외)
            continue
        by_thread[tid].append((_us(t), ip_names[m.group(1)], sql.strip()))

    txns = []
    for tid, events in by_thread.items():
        cur = None
        for t, server, sql in events:
            if cur is None:
                cur = {"conn": tid, "server": server, "events": [], "reads": {}, "writes": {}, "commit": None}
            cur["events"].append((t, sql))
            r = READ.match(sql)
            if r:
                cur["reads"].setdefault(r.group(1).lower(), t)
            w = WRITE.match(sql)
            if w:
                cur["writes"].setdefault(next(g for g in w.groups() if g).lower(), t)
            if sql.lower() in ("commit", "rollback"):
                cur["commit"] = t
                txns.append(cur)
                cur = None
        if cur:
            txns.append(cur)
    return [x for x in txns if x["reads"] or x["writes"]]


def races(txns):
    """둘 다 상대 커밋 전에 같은 테이블을 읽고, 둘 다 그 테이블에 쓴 트랜잭션 쌍"""
    found = []
    done = [x for x in txns if x["commit"]]
    for i in range(len(done)):
        for j in range(i + 1, len(done)):
            a, b = done[i], done[j]
            for table in set(a["reads"]) & set(b["reads"]) & set(a["writes"]) & set(b["writes"]):
                if a["reads"][table] < b["commit"] and b["reads"][table] < a["commit"]:
                    found.append((a, b, table))
    return found


def timeline(a, b, width=60):
    """경합 쌍의 SQL을 시간순으로 합친다. 시각은 둘 중 먼저 시작한 쪽 기준 ms"""
    t0 = min(a["events"][0][0], b["events"][0][0])
    rows = []
    for x in (a, b):
        for t, sql in x["events"]:
            if sql.lower().startswith("set "):   # SET autocommit 등은 생략
                continue
            short = " ".join(sql.split())
            rows.append((t, f"{(t - t0) / 1000:7.1f}", f"conn-{x['conn']}", x["server"],
                         short if len(short) <= width else short[:width - 1] + "…"))
    return [r[1:] for r in sorted(rows)]

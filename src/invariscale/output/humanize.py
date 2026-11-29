"""경합 SQL 을 사람이 읽는 말로 바꿔, 터미널 화면의 '증거' 줄을 만든다.

예 (재고, 서버 3대)
    SQL 기록 (sqllog.timeline)                          →  화면 증거 (이 모듈)
      3.0  conn-12 app-2  select … from stock …            app-2  21:11:30.003   재고 읽음
      3.2  conn-11 app-3  select … from stock …            app-3  21:11:30.003   재고 읽음   ← 끼어듦 (app-2 커밋 전)
      5.0  conn-12 app-2  insert into orders …             app-2  21:11:30.005   주문 저장 · 재고 변경 · 커밋
      5.3  conn-11 app-3  insert into orders …             app-3  21:11:30.005   주문 저장 · 재고 변경 · 커밋
      6.5  conn-12 app-2  update stock …
      …

줄이는 방법
    트랜잭션마다 두 줄만 남긴다.
      1) 경합한 테이블을 '처음 읽은' 순간          → "재고 읽음"
      2) 처음 쓴 순간부터 커밋까지의 쓰기를 한 줄로 → "주문 저장 · 재고 변경 · 커밋"
    두 트랜잭션의 줄을 시각 순으로 섞으면 "둘 다 읽고 → 둘 다 썼다"는 모양이 한눈에 보인다.
    나중에 읽은 쪽이 상대의 커밋 전에 읽었으면 "← 끼어듦 (상대 커밋 전)" 표시를 붙인다.

표 이름 → 말
    시나리오의 labels 항목을 쓴다 (예: labels: {stock: 재고, orders: 주문}).
    없으면 표 이름을 그대로 쓴다 ("stock 읽음").

한계
    DB 쿼리 기록에는 SQL 문장과 시각만 있고 '읽은 값'은 없다. 그래서 "재고 읽음 → 1" 처럼 값을 보여 줄 수 없다.
"""
from __future__ import annotations

from datetime import datetime

from invariscale.engine.sqllog import WRITE

# 쓰기 종류 → 화면 동사
_VERB = {"update": "변경", "insert": "저장", "delete": "삭제"}


def write_phrase(sql: str, labels: dict[str, str]) -> str | None:
    """쓰기 SQL 이면 "주문 저장" 같은 말, 아니면 None."""
    m = WRITE.match(sql)
    if not m:
        return None
    table = next(g for g in m.groups() if g).lower()
    kind = sql.lstrip().split(None, 1)[0].lower()       # update / insert / delete
    return f"{labels.get(table, table)} {_VERB.get(kind, kind)}"


def clock(us: int) -> str:
    """epoch 마이크로초 → 이 컴퓨터 시간대의 '시:분:초.밀리초' (예: 21:11:30.003)."""
    return datetime.fromtimestamp(us / 1_000_000).strftime("%H:%M:%S.%f")[:-3]


def race_lines(a: dict, b: dict, table: str, labels: dict[str, str]) -> list[tuple[int, str, str, str]]:
    """경합 쌍 하나를 화면용 줄 목록으로 바꾼다.

    인자
        a, b    sqllog.transactions() 가 만든 트랜잭션 두 개
        table   두 트랜잭션이 모두 읽고 쓴 테이블 (sqllog.races 결과)
        labels  표 이름 → 말
    반환
        시각 순으로 정렬된 [(시각us, 서버, 문구, 표시)]
        표시는 "← 끼어듦 (app-2 커밋 전)" 또는 빈 문자열
    """
    lines = []
    for me, other in ((a, b), (b, a)):
        read_at = me["reads"][table]
        # 1) 읽은 줄. 내가 상대보다 늦게 읽었고, 그때 상대가 아직 커밋 전이었으면 '끼어듦'
        marker = ""
        if read_at > other["reads"][table] and read_at < other["commit"]:
            # 같은 서버끼리의 경합이면 서버 이름만으로는 누구인지 모르므로 '앞 요청'이라고 쓴다
            who = "앞 요청" if other["server"] == me["server"] else other["server"]
            marker = f"← 끼어듦 ({who} 커밋 전)"
        lines.append((read_at, me["server"], f"{labels.get(table, table)} 읽음", marker))

        # 2) 쓰기 묶음 줄: '읽은 뒤'의 첫 쓰기 시각에, 읽은 뒤 쓴 것들을 차례로 + 커밋
        #    (실제 앱은 읽기 전에 다른 표를 먼저 쓰기도 한다 — 예: Shopizer 는 주문 INSERT 후 재고를 읽음.
        #     읽기 전 쓰기까지 넣으면 쓰기 줄이 읽기 줄보다 앞에 찍혀 '읽고 → 썼다'는 모양이 안 보인다)
        phrases, first_write = [], None
        for t, sql in me["events"]:
            if t < read_at:
                continue
            p = write_phrase(sql, labels)
            if p:
                first_write = first_write or t
                if p not in phrases:                    # 같은 표에 두 번 쓰면 한 번만 적는다
                    phrases.append(p)
        if first_write is not None:
            end = "커밋" if me["commit"] and any(s.lower() == "commit" for _, s in me["events"]) else "롤백"
            lines.append((first_write, me["server"], " · ".join(phrases + [end]), ""))
    return sorted(lines)


def pick_race(round_rec: dict):
    """한 회차의 경합 쌍 중 화면에 보여 줄 하나를 고른다. 없으면 None.

    서로 다른 서버끼리의 쌍을 먼저 고른다. 서버 3대 조건에서 결함의 핵심이 '서버 사이'의 경합이기 때문이다.
    같은 순위면 먼저 시작한 쌍을 고른다 (결과가 매번 같게).
    """
    races = round_rec.get("races") or []
    if not races:
        return None
    return sorted(races, key=lambda x: (x[0]["server"] == x[1]["server"],
                                        min(x[0]["events"][0][0], x[1]["events"][0][0])))[0]

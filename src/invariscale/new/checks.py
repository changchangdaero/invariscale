"""④ 자동 점검 4개 — AI 가 쓴 시나리오를 실제로 돌려 보고, 믿을 수 없는 시나리오를 걸러 낸다.

    점검 1  실행됨            setup·불변식·관찰 SQL 이 오류 없이 실행된다
    점검 2  처음 상태에서 참    setup 직후 모든 불변식이 1 이다          (초기 상태 자체가 규칙 위반이면 안 됨)
    점검 3  한 명씩이면 참      요청을 차례로 5회차 보내도 모두 1 이다     (너무 빡빡한 규칙 — 정상 동작까지 위반으로 잡음 — 을 거름)
    점검 4  이중 처리면 거짓    요청 1건 뒤 그 요청의 쓰기 SQL 을 한 번 더 실행하면 불변식 중 하나가 0 이 된다
                               (너무 헐렁한 규칙 — 진짜 결함도 못 잡음 — 을 거름)

점검 4 를 이렇게 하는 이유
    동시성 결함이 DB 에 남기는 흔적은 결국 "같은 처리가 두 번 기록된 상태"다 (주문 2건, 결제 2건 …).
    예시 요청이 실행한 쓰기 SQL(예: INSERT INTO orders …)을 그대로 한 번 더 실행하면 그 상태를 일부러 만들 수 있다.
    이때도 불변식이 모두 1 이면, 그 불변식으로는 실제 결함도 잡을 수 없다.

점검 3 이 떨어졌을 때 AI 에게 되돌려 보내지 않는 이유
    '한 명씩 보내도 규칙이 깨진다'에는 두 가지 뜻이 있다.
      ① 규칙이 너무 빡빡하다 (정상 동작까지 위반으로 잡음)            → 규칙을 고쳐야 함
      ② 앱에 한 명씩 보내도 깨지는 로직 결함이 있다 (Shopizer '담아 두고 결제') → 규칙은 맞고 앱이 틀림
    도구는 둘을 구분할 수 없다. ② 인데 AI 에게 "너무 빡빡하다"고 되돌리면 AI 가 결함에 맞춰 규칙을 느슨하게
    고쳐, 검증 장치가 오히려 결함을 숨기게 된다. 그래서 점검 3 실패는 사람이 판단한다 (new/flow.py).
    점검은 정상이라고 믿는 기준 버전의 앱에서 돌리는 것이 전제다.

한계
    쓰기가 '값을 덮어쓰는 UPDATE' 뿐인 기능(예: 상태를 PAID 로 바꾸기만 함)은 두 번 실행해도 상태가 같아서
    점검 4 를 통과할 수 없다. 그런 기능은 사람이 시나리오를 직접 쓰는 것이 낫다.
"""
from __future__ import annotations

from dataclasses import dataclass

from invariscale.config import Config
from invariscale.engine import sqllog
from invariscale.engine.db import Db
from invariscale.engine.sender import send_round
from invariscale.errors import ScenarioError

SEQUENTIAL_ROUNDS = 5      # 점검 3 에서 돌릴 회차 수


@dataclass
class CheckResult:
    """점검 하나의 결과. detail 은 실패 이유 (AI 에게 그대로 돌려줘 고치게 한다)."""

    number: int
    name: str
    ok: bool
    detail: str = ""


def _false_invariants(db: Db, scn: dict) -> list[str]:
    """지금 DB 상태에서 거짓(0)인 불변식 이름들."""
    return [name for name, ok in db.check_invariants(scn["invariants"]) if not ok]


def run_checks(cfg: Config, db: Db, root: Db, ip_names: dict[str, str], scn: dict,
               skip_sequential: bool = False) -> list[CheckResult]:
    """점검 1~4 를 차례로 돌린다. 앞 점검이 실패하면 뒤 점검은 의미가 없으므로 거기서 멈춘다.

    skip_sequential: 사람이 점검 3 실패를 '앱의 로직 결함'으로 판단했을 때 True — 점검 3 은 건너뛰고(기록은 남김)
                     점검 4(너무 헐렁한 규칙)는 그대로 돌린다.
    """
    results: list[CheckResult] = []

    # 점검 1: SQL 이 실행되나
    try:
        db.execute_all(scn["setup"])
        db.check_invariants(scn["invariants"])
        db.observe(scn["observe"])
    except ScenarioError as e:
        results.append(CheckResult(1, "SQL 실행", False, e.message))
        return results
    results.append(CheckResult(1, "SQL 실행", True))

    # 점검 2: 처음 상태에서 참인가
    db.execute_all(scn["setup"])
    bad = _false_invariants(db, scn)
    if bad:
        results.append(CheckResult(2, "처음 상태에서 규칙이 참", False,
                                   f"setup 직후인데 불변식이 거짓(0): {', '.join(bad)}"))
        return results
    results.append(CheckResult(2, "처음 상태에서 규칙이 참", True))

    # 점검 3: 한 명씩 보내면 참인가 (너무 빡빡하지 않은가)
    if skip_sequential:
        results.append(CheckResult(3, "한 명씩 보내면 규칙이 참", True, "사람이 '앱의 로직 결함'으로 판단해 건너뜀"))
    for k in range(1, 0 if skip_sequential else SEQUENTIAL_ROUNDS + 1):
        db.execute_all(scn["setup"])
        send_round(cfg.target, scn["request"], scn["concurrency"], concurrent=False)
        bad = _false_invariants(db, scn)
        if bad:
            try:
                seen = ", ".join(f"{n} {v}" for n, v in db.observe(scn["observe"]).items())
            except ScenarioError:
                seen = ""
            results.append(CheckResult(3, "한 명씩 보내면 규칙이 참", False,
                                       f"요청 {scn['concurrency']}개를 한 명씩 차례로 보냈는데({k}회차) 불변식이 거짓: "
                                       f"{', '.join(bad)}" + (f" (그때 값: {seen})" if seen else "") +
                                       " — 규칙이 너무 빡빡하거나, 앱에 한 명씩 보내도 깨지는 로직 결함이 있다"))
            return results
    if not skip_sequential:
        results.append(CheckResult(3, "한 명씩 보내면 규칙이 참", True))

    # 점검 4: 같은 처리를 두 번 기록하면 거짓인가 (너무 헐렁하지 않은가)
    db.execute_all(scn["setup"])
    root.clear_log()
    rec = send_round(cfg.target, scn["request"], 1, concurrent=False)[0]
    writes = [" ".join(s.split()) for tx in sqllog.transactions(root.fetch_log(), ip_names)
              for _, s in tx["events"] if sqllog.WRITE.match(s)]
    if not writes:
        results.append(CheckResult(4, "이중 처리면 규칙이 거짓", False,
                                   f"setup 상태에서 요청 1건을 보냈는데(응답 {rec['status']}) 앱이 DB 에 아무것도 쓰지 않았다 — "
                                   f"setup 이 요청이 성공할 수 있는 상태를 만들지 못했다"))
        return results
    try:
        db.execute_all(writes, "이중 처리 흉내(쓰기 SQL 재실행)")
    except ScenarioError as e:
        results.append(CheckResult(4, "이중 처리면 규칙이 거짓", False, f"쓰기 SQL 을 다시 실행하지 못함: {e.message}"))
        return results
    if not _false_invariants(db, scn):
        results.append(CheckResult(4, "이중 처리면 규칙이 거짓", False,
                                   "요청 1건의 쓰기를 한 번 더 실행해 '두 번 처리된 상태'를 만들었는데 불변식이 모두 참 — "
                                   f"실제 동시성 결함도 못 잡는 규칙이다 (다시 실행한 SQL: {'; '.join(writes)})"))
        return results
    results.append(CheckResult(4, "이중 처리면 규칙이 거짓", True))
    return results

"""'어느 조건에서부터 깨졌나'와 '잠금 구간 기록'으로 의심 원인을 고른다.

판정 규칙 (위에서부터 차례로 본다)

    처음 위반이 난 조건    추가 단서                                  판정 종류(kind)
    ─────────────────    ───────────────────────────────────────    ─────────────────
    없음                  —                                          pass           미재현
    C1 (순차 · 1대)       —                                          logic          동시성과 무관한 로직 오류
    C2 (동시 · 1대)       성공 요청에 잠금 기록이 없음                   no_guard       막는 장치 없음
    C2 (동시 · 1대)       같은 서버에서 잠금 구간이 겹치지 않았는데 둘 이상 성공  early_release  잠금이 커밋 전에 풀림
    C2 (동시 · 1대)       위 둘 다 판단 불가                            c2_unknown     둘 중 하나
    C3 (동시 · 3대)만      —                                          local_lock     서버 안에서만 막는 잠금

왜 이 규칙이 성립하나 (조건 사이에 바뀌는 것이 하나뿐이라서)
    C1 → C2 는 '동시 여부'만, C2 → C3 은 '서버 수'만 바뀐다 (DB, 연결 풀 총량, 요청 수는 고정).
    그래서 C3 에서 처음 깨졌다면 원인은 서버 수에 있고,
    서버 수에 따라 효과가 달라지는 대표적인 장치가 '서버 안에서만 통하는 잠금(synchronized 등)'이다.

주의
    이 판정은 '확정'이 아니라 근거를 붙인 '의심 원인'이다. 리포트에도 그렇게 쓴다.
    위반이 안 나왔다고 결함이 없다는 뜻은 아니다 (반복 30회면 위반 확률 상한 약 11%).
"""
from __future__ import annotations

from invariscale.model import (KIND_C2_UNKNOWN, KIND_EARLY_RELEASE, KIND_LOCAL_LOCK, KIND_LOGIC, KIND_NO_GUARD,
                               KIND_PASS, ConditionResult, Verdict)


def lock_pattern(round_rec: dict) -> str | None:
    """위반 회차 하나에서, 성공한 요청들의 잠금 구간 기록을 보고 모양을 분류한다.

    반환
        "serialized"  같은 서버의 성공 요청 둘 이상이 잠금 구간을 겹치지 않고 차례로 지났는데도
                      둘 다 성공했다. 잠금은 제 역할(줄 세우기)을 했는데 결과가 틀렸다는 뜻이므로,
                      잠금이 풀린 뒤 커밋되기 전에 다음 요청이 옛 값을 읽었다고 본다.
        "none"        성공 요청 어디에도 잠금 기록이 없다. 잠금이 없거나, 앱이 기록을 안 남긴다.
        None          판단할 단서가 부족하다.
    잠금 기록은 앱이 응답 헤더(X-Lock-Enter-Us / X-Lock-Exit-Us)로 알려 준다 (sender.py 참고).
    """
    ok = [r for r in round_rec["requests"] if 200 <= r["status"] < 300]
    if ok and not any(r["lock_enter_us"] for r in ok):
        return "none"
    by_server: dict[str, list[dict]] = {}
    for r in ok:
        by_server.setdefault(r["server"], []).append(r)
    for lst in by_server.values():
        if len(lst) >= 2 and all(r["lock_enter_us"] for r in lst):
            spans = sorted((r["lock_enter_us"], r["lock_exit_us"]) for r in lst)
            # 앞 요청이 잠금에서 나온 뒤에 다음 요청이 들어갔다 = 차례로 지났다
            if all(spans[i][1] <= spans[i + 1][0] for i in range(len(spans) - 1)):
                return "serialized"
    return None


def judge(conditions: list[ConditionResult]) -> Verdict:
    """조건별 결과를 보고 Verdict 를 만든다 (모듈 설명의 판정 규칙 표).

    conditions 는 시나리오에 적힌 순서(C1 → C2 → C3)여야 한다. '처음 깨진 조건'을 찾기 때문이다.
    """
    first = next((c for c in conditions if c.violations > 0), None)
    if first is None:
        return Verdict(
            kind=KIND_PASS, first_condition=None,
            observed="모두 미재현",
            cause="위반이 관찰되지 않음 — 결함이 없다는 증명은 아님 (신뢰구간 상한 참고)",
            next_step="반복 수·동시 요청 수를 늘리거나 지연 주입으로 재확인",
            basis="모든 조건에서 불변식 통과",
        )

    cond = first.condition
    if not cond["concurrent"]:
        # 한 명씩 차례로 보내도 깨진다 → 동시성이 원인일 수 없다
        return Verdict(
            kind=KIND_LOGIC, first_condition=cond,
            observed=f"{cond['id']}부터 위반",
            cause="동시성과 무관한 로직 오류",
            next_step="단일 요청으로 재현되는지 확인",
            basis="순차 요청에서도 불변식 위반",
        )

    if cond["servers"] == 1:
        # 서버 1대인데 동시 요청에서 깨진다 → 잠금이 없거나, 있어도 커밋 전에 풀린다
        pattern = lock_pattern(first.first_violation_record())
        observed = f"{cond['id']}부터 위반 (서버 1대 동시 요청에서도 깨짐)"
        if pattern == "serialized":
            return Verdict(
                kind=KIND_EARLY_RELEASE, first_condition=cond, observed=observed,
                cause="잠금이 트랜잭션 커밋 전에 풀림 — 잠금은 요청을 차례로 세웠지만, "
                      "다음 요청이 커밋 전의 옛 값을 읽음",
                next_step="잠금 해제를 커밋 뒤로 옮기거나(잠금 구간을 트랜잭션 전체로), DB에서 차감",
                basis="같은 서버의 성공 요청들이 잠금 구간을 겹치지 않고 차례로 지났는데도 둘 이상 성공",
            )
        if pattern == "none":
            return Verdict(
                kind=KIND_NO_GUARD, first_condition=cond, observed=observed,
                cause="동시 요청을 막는 장치가 없음 — 요청들이 같은 상태를 읽고 각자 처리함",
                next_step="조건부 UPDATE·유니크 제약·DB 잠금 등 DB에서 배제하는 방식으로 변경",
                basis="성공 요청에 잠금 구간 기록이 없음 (잠금이 없거나 앱이 기록을 남기지 않음)",
            )
        return Verdict(
            kind=KIND_C2_UNKNOWN, first_condition=cond, observed=observed,
            cause="동시 요청을 막는 장치가 없거나, 잠금이 트랜잭션 커밋 전에 풀림",
            next_step="두 요청이 같은 값을 읽었는지(경합 SQL), 잠금이 있다면 커밋 시점 확인",
            basis="서버 1대 동시 요청에서 위반",
        )

    # 서버 1대에서는 순차·동시 모두 통과했고, 여러 대에서 처음 깨졌다
    return Verdict(
        kind=KIND_LOCAL_LOCK, first_condition=cond,
        observed=f"서버 {cond['servers']}대({cond['id']})에서만 관찰",
        cause="서버(프로세스) 안에서만 막는 잠금 (synchronized, ReentrantLock 등)",
        next_step="잠금을 DB나 공용 저장소(조건부 UPDATE, 유니크 제약, SELECT … FOR UPDATE, 분산 잠금)로",
        basis="서버 1대에서는 순차·동시 모두 통과, 여러 대에서만 위반",
    )

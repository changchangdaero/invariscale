"""'어느 조건에서부터 깨졌나'와 'DB 쿼리 기록(또는 잠금 구간 기록)'으로 의심 원인을 고른다.

판정 규칙 (위에서부터 차례로 본다)

    처음 위반이 난 조건    추가 단서                                         판정 종류(kind)
    ─────────────────    ──────────────────────────────────────────────    ─────────────────
    없음                  요청이 한 번도 성공 못 한 조건이 있음                   invalid        검사 무효 (종료 코드 3)
    없음                  정상 거절이 아닌 '예상 밖 실패'가 1건이라도 있음          invalid        검사 무효 (종료 코드 3)
    없음                  —                                                 pass           미재현
    C1 (순차 · 1대)       —                                                 logic          동시성과 무관한 로직 오류
    C2 (동시 · 1대)       [SQL] 경합 쌍 중 하나라도 '같이 읽음'                  no_guard       막는 장치 없음
    C2 (동시 · 1대)       [SQL] '같이 읽음'은 한 번도 없고 '쓴 뒤·커밋 전에 읽음'만  early_release  잠금이 커밋 전에 풀림
    C2 (동시 · 1대)       [헤더] SQL 단서가 없을 때 앱의 잠금 구간 기록으로 대신     (위 둘 중 하나)
    C2 (동시 · 1대)       위 단서가 모두 없음                                   c2_unknown     둘 중 하나
    C3 (동시 · 3대)만      —                                                 local_lock     잠금이 서버 안에서만 통함

C2 에서 두 원인을 가르는 방법 (DB 쿼리 기록만 쓴다 — 앱을 고칠 필요가 없다)
    경합 쌍(sqllog.races)마다, 경합한 표를 먼저 읽은 트랜잭션을 A, 나중에 읽은 트랜잭션을 B 라고 할 때
      같이 읽음 (overlap)   B 가, A 가 그 표를 읽은 뒤 '다음 SQL 을 실행하기 전에' 읽었다 → 둘이 사실상 동시에 읽었다
      따로 읽음 (gap)       B 가 A 의 다음 SQL 뒤, A 의 커밋 전에 읽었다
    잠금이 '읽기'를 감싸고 있다면 B 는 A 가 잠금 안의 일을 끝낼 때까지 읽을 수 없으므로 '같이 읽음'은 나올 수 없다.
    → 한 번이라도 '같이 읽음'이 있으면 읽기를 막는 장치가 없다는 증거다 (no_guard).
    → '같이 읽음'이 한 번도 없는데도 경합이 났다면, 무언가 읽기를 차례로 세웠지만 커밋 전에 풀어 준 것이다
      (early_release).
    기준을 'A 의 첫 쓰기'가 아니라 'A 가 읽은 다음 SQL'로 잡은 이유: 실제 앱(Shopizer 결제)은 주문·결제 기록을
    먼저 INSERT 하고 재고를 나중에 읽는다. 첫 쓰기를 기준으로 하면 잠금이 없는데도 '따로 읽음'으로 보여
    '커밋 전 풀림'으로 잘못 판정한다. 저장된 기록 전체에서 V1·P1·Shopizer 는 매번 '같이 읽음'이 있었고,
    V4 는 한 번도 없었다 (experiments 의 실험 7·A1 참고).
    예전에는 이 구분을 우리 실험용 앱만 보내는 응답 헤더(잠금 시각)로 했다. 실제 앱에는 그 헤더가 없으므로
    SQL 단서를 먼저 쓰고, 헤더는 쿼리 기록을 껐을 때만 대신 쓴다.

왜 이 규칙이 성립하나 (조건 사이에 바뀌는 것이 하나뿐이라서)
    C1 → C2 는 '동시 여부'만, C2 → C3 은 '서버 수'만 바뀐다 (DB, 연결 풀 총량, 요청 수는 고정).
    그래서 C3 에서 처음 깨졌다면 원인은 서버 수에 있고,
    서버 수에 따라 효과가 달라지는 대표적인 장치가 '서버 안에서만 통하는 잠금(synchronized 등)'이다.

주의
    이 판정은 '확정'이 아니라 근거를 붙인 '의심 원인'이다. 리포트에도 그렇게 쓴다.
    위반이 안 나왔다고 결함이 없다는 뜻은 아니다 (같은 조건의 독립 반복이라는 가정에서, 30회 무위반의
    위반 확률 Wilson 95% 상한은 약 11.4%).

정상 거절과 예상 밖 실패 (검사 무효 ②)
    요청 10개 중 9개가 인증 오류로 실패하고 1개만 처리됐다면 사실상 동시 요청은 1개다. 경합이 날 수 없으니
    '위반 없음'은 안전하다는 뜻이 아니다. 그래서 실패를 둘로 나눈다.
      정상 거절     업무 규칙에 따른 거절 (재고 부족 409, Shopizer 의 400 등) — 시나리오의 expected_rejections
      예상 밖 실패  그 밖의 모든 실패 — 5xx, 인증·경로 오류(401/403/404 …), 연결 실패
    expected_rejections 를 적지 않은 시나리오는 4xx 중 설정 오류를 뜻하는 코드(DEFAULT_SETUP_ERRORS)를 뺀 나머지를
    정상 거절로 본다. 준비 단계(request.prepare)의 거절도 같은 기준으로 본다 (예: 재고가 없어 장바구니 담기 거절).
    위반이 관측된 경우에는 판정을 바꾸지 않고 warnings 에 남긴다 — DB 에 남은 위반 상태 자체는 사실이기 때문이다.
"""
from __future__ import annotations

from invariscale.model import (KIND_C2_UNKNOWN, KIND_EARLY_RELEASE, KIND_INVALID, KIND_LOCAL_LOCK, KIND_LOGIC,
                               KIND_NO_GUARD, KIND_PASS, ConditionResult, Verdict)


def sql_pattern(cond: ConditionResult) -> tuple[str | None, int, int]:
    """조건 하나의 모든 위반 회차에서 경합 쌍을 모아 '같이 읽음 / 쓴 뒤·커밋 전' 을 센다 (모듈 설명 참고).

    반환
        (모양, 같이 읽음 쌍 수, 전체 경합 쌍 수)
        모양  "overlap" — 같이 읽은 쌍이 하나라도 있음 → 막는 장치 없음
              "gap"     — 같이 읽은 쌍이 없고, 쓴 뒤·커밋 전에 읽은 쌍만 있음 → 잠금이 커밋 전에 풀림
              None      — 쿼리 기록이 없거나 경합 쌍을 못 찾음 (판단 불가)
    """
    overlap = gap = total = 0
    for rec in cond.round_records:
        for a, b, table in rec.get("races") or []:
            first, second = sorted((a, b), key=lambda t: t["reads"][table])
            first_read, second_read = first["reads"][table], second["reads"][table]
            # A 가 그 표를 읽은 뒤 실행한 다음 SQL 의 시각 (없으면 커밋 시각)
            later = [t for t, _ in first["events"] if t > first_read]
            first_next = min(later) if later else first["commit"]
            total += 1
            if second_read < first_next:
                overlap += 1
            elif second_read < first["commit"]:
                gap += 1
    if overlap:
        return "overlap", overlap, total
    if gap:
        return "gap", overlap, total
    return None, overlap, total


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


DEFAULT_SETUP_ERRORS = {401, 403, 404, 405, 415}   # 업무 거절이 아니라 시나리오·환경 설정이 틀렸다는 신호


def failure_counts(cond: ConditionResult, expected: list[int] | None) -> dict[str, int]:
    """조건 하나의 요청들을 성공 / 정상 거절 / 예상 밖 실패 로 센다. 예상 밖 실패는 코드별로도 센다.

    expected: 시나리오의 expected_rejections (정상 거절로 볼 HTTP 코드). None 이면 기본 규칙 (모듈 설명).
    """
    def is_rejection(code: int | None) -> bool:
        if code is None:
            return False
        if expected is not None:
            return code in expected
        return 400 <= code < 500 and code not in DEFAULT_SETUP_ERRORS

    out = {"success": 0, "rejected": 0, "unexpected": 0}
    for r in cond.round_records:
        for q in r["requests"]:
            st = q["status"]
            if 200 <= st < 300:
                out["success"] += 1
            elif is_rejection(st if st else q.get("prepare_status")):
                out["rejected"] += 1
            else:
                out["unexpected"] += 1
                code = st or q.get("prepare_status")
                key = f"코드 {code}" + (" (준비 단계)" if not st and code else "") if code else "연결·응답 오류"
                out[key] = out.get(key, 0) + 1
    return out


def _unexpected_text(bad: list[tuple[ConditionResult, dict]]) -> str:
    parts = []
    for c, f in bad:
        kinds = ", ".join(f"{k} {v}건" for k, v in f.items() if k not in ("success", "rejected", "unexpected"))
        parts.append(f"{c.id} {f['unexpected']}건 ({kinds})")
    return "; ".join(parts)


def judge(conditions: list[ConditionResult], expected_rejections: list[int] | None = None) -> Verdict:
    """조건별 결과를 보고 Verdict 를 만든다 (모듈 설명의 판정 규칙 표).

    conditions 는 시나리오에 적힌 순서(C1 → C2 → C3)여야 한다. '처음 깨진 조건'을 찾기 때문이다.
    expected_rejections 는 시나리오에 적힌 '정상 거절' 응답 코드 (없으면 기본 규칙).
    """
    counts = [(c, failure_counts(c, expected_rejections)) for c in conditions]
    bad = [(c, f) for c, f in counts if f["unexpected"]]
    verdict = _judge(conditions, bad, expected_rejections)
    if bad and verdict.violated:
        verdict.warnings.append(f"일부 요청이 예상 밖 이유로 실패 — {_unexpected_text(bad)}. "
                                "위반은 관측됐지만, 실패한 요청만큼 동시 요청이 줄었을 수 있음")
    return verdict


def _judge(conditions: list[ConditionResult], bad: list[tuple[ConditionResult, dict]],
           expected_rejections: list[int] | None) -> Verdict:
    """judge 의 본체. bad 는 예상 밖 실패가 있는 조건과 그 집계."""
    first = next((c for c in conditions if c.violations > 0), None)
    if first is None:
        # 위반이 없더라도, 어떤 조건에서 요청이 한 번도 성공하지 않았다면 그건 '안전'이 아니라 '검사가 안 된 것'이다.
        # 예) setup 이 이전 회차의 기록(결제 키 등)을 지우지 못해 모든 요청이 '이미 처리됨'으로 거절된 경우.
        #     결함이 있는 코드라도 아무 요청도 처리되지 않으니 규칙이 깨질 수 없다.
        dead = [c for c in conditions
                if not any(200 <= q["status"] < 300 for r in c.round_records for q in r["requests"])]
        if dead:
            ids = ", ".join(c.id for c in dead)
            return Verdict(
                kind=KIND_INVALID, first_condition=None,
                observed=f"위반 없음 — 하지만 {ids}에서 성공한 요청이 한 번도 없음",
                cause="검사 무효: 요청이 하나도 처리되지 않아 규칙이 깨질 기회가 없었음",
                next_step="setup 이 매 회차 '요청이 성공할 수 있는 상태'를 만드는지 확인 (이전 회차의 기록을 모두 지우는지)",
                basis=f"{ids}의 모든 회차에서 2xx 응답 0건",
            )
        if bad:
            # 일부만 처리됐다면 그만큼 동시 요청이 줄어 경합이 날 기회도 줄었다 → '위반 없음'을 믿을 수 없다
            return Verdict(
                kind=KIND_INVALID, first_condition=None,
                observed=f"위반 없음 — 하지만 정상 거절이 아닌 실패가 있음: {_unexpected_text(bad)}",
                cause="검사 무효: 일부 요청이 업무 거절이 아닌 이유(서버 오류·인증·설정·연결)로 실패해 동시성 검사가 제대로 되지 않았음",
                next_step="실패 응답(requests.csv 의 status·error)을 확인하고 시나리오나 환경을 고칠 것. "
                          "업무상 정상 거절이라면 시나리오의 expected_rejections 에 그 코드를 적을 것",
                basis="정상 거절로 볼 응답 코드: " + (", ".join(map(str, expected_rejections)) if expected_rejections is not None
                                                 else f"4xx (단 {', '.join(map(str, sorted(DEFAULT_SETUP_ERRORS)))} 제외)"),
            )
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
            next_step="규칙을 확인하는 코드가 실제로 쓰는 시점에 있는지 확인 "
                      "(예: 장바구니 담을 때만 재고를 확인하고 결제 때는 안 함 — 그 사이 상태가 바뀜)",
            basis="순차 요청에서도 불변식 위반",
        )

    if cond["servers"] == 1:
        # 서버 1대인데 동시 요청에서 깨진다 → 잠금이 없거나, 있어도 커밋 전에 풀린다
        observed = f"{cond['id']}부터 위반 (서버 1대 동시 요청에서도 깨짐)"
        early = dict(
            kind=KIND_EARLY_RELEASE, first_condition=cond, observed=observed,
            cause="잠금이 트랜잭션 커밋 전에 풀림 — 잠금은 요청을 차례로 세웠지만, "
                  "다음 요청이 커밋 전의 옛 값을 읽음",
            next_step="잠금 해제를 커밋 뒤로 옮기거나(잠금 구간을 트랜잭션 전체로), DB에서 차감",
        )
        no_guard = dict(
            kind=KIND_NO_GUARD, first_condition=cond, observed=observed,
            cause="동시 요청을 막는 장치가 없음 — 요청들이 같은 상태를 읽고 각자 처리함",
            next_step="조건부 UPDATE·유니크 제약·DB 잠금 등 DB에서 배제하는 방식으로 변경",
        )

        # 1순위: DB 쿼리 기록 (앱 수정 없이 얻을 수 있는 단서)
        shape, n_overlap, n_total = sql_pattern(first)
        if shape == "overlap":
            return Verdict(**no_guard,
                           basis=f"DB 쿼리 기록: 경합 쌍 {n_total}개 중 {n_overlap}개에서 두 요청이 같은 표를 "
                                 f"사실상 동시에 읽음 — 앞 요청이 다음 SQL 을 실행하기도 전에 (읽기를 막는 장치가 없다는 뜻)")
        if shape == "gap":
            return Verdict(**early,
                           basis=f"DB 쿼리 기록: 경합 쌍 {n_total}개 모두 앞 요청이 읽고 다음 일을 한 뒤·커밋하기 전에 "
                                 f"다음 요청이 읽음, 동시에 읽은 쌍은 0개 (읽기는 차례로 세워졌지만 커밋 전에 풀림)")

        # 2순위: 앱이 응답 헤더로 알려 준 잠금 구간 (쿼리 기록을 껐을 때)
        pattern = lock_pattern(first.first_violation_record())
        if pattern == "serialized":
            return Verdict(**early,
                           basis="잠금 구간 기록: 같은 서버의 성공 요청들이 잠금 구간을 겹치지 않고 차례로 지났는데도 "
                                 "둘 이상 성공")
        if pattern == "none":
            return Verdict(**no_guard,
                           basis="잠금 구간 기록: 성공 요청에 잠금 구간 기록이 없음 (잠금이 없거나 앱이 기록을 남기지 않음 — "
                                 "후자라면 구분이 틀릴 수 있으니 쿼리 기록을 켜고 다시 실행 권장)")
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
        cause="잠금이 서버(프로세스) 안에서만 통함 (synchronized, ReentrantLock 등) — 서버 1대에선 막혔지만 여러 대에선 뚫림",
        next_step="잠금을 DB나 공용 저장소(조건부 UPDATE, 유니크 제약, SELECT … FOR UPDATE, 분산 잠금)로",
        basis="서버 1대에서는 순차·동시 모두 통과, 여러 대에서만 위반",
    )

"""'정상 거절'과 '예상 밖 실패'를 가르는 판정 규칙 테스트 (verdict.failure_counts, judge 의 검사 무효 ②).

왜 필요한가
    요청 10개 중 9개가 인증 오류로 실패하고 1개만 처리되면 사실상 동시 요청은 1개라 경합이 날 수 없다.
    그런데도 '위반 없음'으로 끝나면 결함이 있는 코드를 통과시킨다. 이 테스트는 그런 실행이
    '통과'가 아니라 '검사 무효'로 분류되는지, 그리고 업무상 정상 거절(재고 부족 409 등)은
    그대로 통과로 남는지 확인한다. Docker 없이 판정 함수만 검사한다.

실행:  python -m pytest tests -q
"""
from invariscale.model import KIND_INVALID, KIND_LOCAL_LOCK, KIND_PASS, ConditionResult
from invariscale.verdict import failure_counts, judge

CONDS = [{"id": "C1", "label": "한 명씩 · 1대", "servers": 1, "concurrent": False},
         {"id": "C2", "label": "동시 · 1대", "servers": 1, "concurrent": True},
         {"id": "C3", "label": "동시 · 3대", "servers": 3, "concurrent": True}]


def req(status: int, prepare_status: int | None = None) -> dict:
    """요청 하나의 기록 (판정에 쓰는 칸만)."""
    return {"status": status, "prepare_status": prepare_status, "server": None, "lock_enter_us": None,
            "lock_exit_us": None, "error": None}


def cond(i: int, statuses: list[dict], violations: int = 0) -> ConditionResult:
    """회차 하나짜리 조건 결과. violations 가 있으면 첫 회차를 위반으로 둔다."""
    rec = {"round": 1, "requests": statuses, "violated": ["규칙"] if violations else [], "sql": []}
    return ConditionResult(condition=CONDS[i], round_records=[rec], violations=violations,
                           first_violation=1 if violations else None, by_invariant={}, server_names={},
                           ip_names={}, distribution={})


def test_business_rejections_still_pass():
    """1건 성공 + 9건 재고 부족(409) — 정상 동작이므로 통과."""
    ok = [req(201)] + [req(409)] * 9
    v = judge([cond(0, ok), cond(1, ok), cond(2, ok)], [409])
    assert v.kind == KIND_PASS


def test_auth_errors_make_run_invalid():
    """1건 성공 + 9건 인증 오류(401) — 동시성 검사가 성립하지 않으므로 검사 무효."""
    ok = [req(201)] + [req(409)] * 9
    broken = [req(201)] + [req(401)] * 9
    v = judge([cond(0, ok), cond(1, broken), cond(2, ok)], [409])
    assert v.kind == KIND_INVALID
    assert "C2 9건" in v.observed and "코드 401 9건" in v.observed


def test_default_rule_without_declaration():
    """expected_rejections 를 안 적으면 4xx 는 정상 거절, 단 401/403/404 등 설정 오류와 5xx·연결 실패는 예상 밖."""
    c = cond(1, [req(201), req(409), req(400), req(401), req(500), req(0)])
    f = failure_counts(c, None)
    assert (f["success"], f["rejected"], f["unexpected"]) == (1, 2, 3)


def test_prepare_stage_rejection_is_business():
    """준비 단계(장바구니 담기)가 재고 부족 400 으로 거절된 것은 정상 거절 — Shopizer 의 한 명씩 조건."""
    c = cond(0, [req(200)] + [req(0, prepare_status=400)] * 9)
    assert failure_counts(c, [400])["unexpected"] == 0


def test_connection_failure_is_unexpected():
    """준비 단계 없이 응답 코드 0(연결 실패)은 예상 밖 실패."""
    c = cond(2, [req(201)] + [req(0)] * 3)
    f = failure_counts(c, [409])
    assert f["unexpected"] == 3 and f["연결·응답 오류"] == 3


def test_violation_kept_with_warning():
    """위반이 관측되면 판정은 그대로 두고, 예상 밖 실패는 주의(warnings)로 남긴다."""
    ok = [req(201)] + [req(409)] * 9
    c3 = [req(201)] * 3 + [req(500)] * 7
    v = judge([cond(0, ok), cond(1, ok), cond(2, c3, violations=1)], [409])
    assert v.kind == KIND_LOCAL_LOCK
    assert v.warnings and "C3 7건" in v.warnings[0]

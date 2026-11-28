"""실행 중 진행 상황을 한 줄씩 출력한다 (1단계: 예전 runner/run.py 와 같은 모양).

engine/runner.py 가 보내는 이벤트를 받아 출력만 한다.
2단계에서는 같은 이벤트로 '한 줄을 제자리에서 갱신하는' 화면을 따로 만든다.

출력 예
    [C3] 동시 · 3대 — 환경 기동 중 (서버 3대)
      C3  1/30 ✗ 초과 판매 없음 (성공 주문 ≤ 초기 재고 1), 재고 보존 (…)
      C3  2/30 ✗ …
"""
from __future__ import annotations

import sys
from typing import Callable, TextIO


def line_printer(repeat: int, out: TextIO | None = None) -> Callable[..., None]:
    """이벤트를 받아 한 줄씩 찍는 함수를 만들어 돌려준다.

    인자
        repeat  조건당 회차 수 ("3/30" 의 30 부분)
        out     출력할 곳. None 이면 표준 출력
    반환
        runner.run_scenario(on_event=...) 에 넘길 함수
    """
    out = out or sys.stdout

    def on_event(kind: str, cond: dict, *args) -> None:
        if kind == "condition_start":
            print(f"[{cond['id']}] {cond['label']} — 환경 기동 중 (서버 {cond['servers']}대)", file=out, flush=True)
        elif kind == "round_done":
            k, violated = args
            mark = "✗ " + ", ".join(violated) if violated else "✓"
            print(f"  {cond['id']} {k:>2}/{repeat} {mark}", file=out, flush=True)
        # env_ready, condition_done 은 1단계에서는 출력하지 않는다 (예전 출력과 같게 유지)

    return on_event

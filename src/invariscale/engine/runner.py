"""조건(C1/C2/C3) × 회차를 실제로 돌려 RunResult 를 만든다. 도구의 심장부.

한 조건의 진행 순서
    0) 환경 띄우기     stack.up(서버 수)  — 조건마다 새로 (stack.py 설명 참고)
    1) 예열            warmup_rounds 번 돌리되 기록하지 않는다.
                       JVM 이 막 뜬 직후에는 첫 요청들이 느려서(클래스 로딩, JIT 등)
                       타이밍이 실제와 달라지므로, 그 구간을 버린다.
    2) 회차 반복 (repeat 번)
       ① setup SQL 로 초기 상태 만들기      (예: 재고를 1로)
       ② DB 쿼리 기록 비우기                (이번 회차의 SQL 만 남기려고)
       ③ 요청 보내기                        (C1 은 차례로, C2·C3 은 동시에) — 모든 응답까지 기다림
       ④ 불변식으로 채점                    (DB 에 직접 물어봄)
       ⑤ observe 값 읽기                    (리포트용)
       ⑥ 위반이면 쿼리 기록을 읽어 경합 쌍 찾기

화면 출력에 대해
    이 모듈은 print 하지 않는다. 진행 상황은 on_event(이벤트 이름, …) 로만 알린다.
    1단계에서는 output/progress.py 가 이 이벤트를 받아 예전과 같은 줄을 찍는다.

이벤트 목록 (on_event 의 첫 인자)
    ("condition_start", 조건 dict)                  환경 띄우기 시작
    ("env_ready",       조건 dict, server_names)    서버 N대 준비 끝
    ("round_done",      조건 dict, 회차 번호, 깨진 불변식 이름 목록)
    ("condition_done",  조건 dict, ConditionResult)
"""
from __future__ import annotations

import time
from collections import Counter
from datetime import datetime
from typing import Callable

from invariscale import verdict
from invariscale.config import Config
from invariscale.engine import sqllog
from invariscale.engine.db import Db
from invariscale.engine.sender import send_round
from invariscale.engine.stack import Stack, check_docker
from invariscale.model import ConditionResult, RunResult

OnEvent = Callable[..., None]


def _ignore(*_args) -> None:
    """on_event 를 안 줬을 때 쓰는 빈 함수 (아무것도 하지 않음)."""


def run_scenario(scn: dict, conditions: list[dict], cfg: Config, *, app_env: dict | None = None,
                 sql_log: bool = True, on_event: OnEvent = _ignore) -> RunResult:
    """시나리오를 조건마다 돌리고, 판정까지 붙인 RunResult 를 돌려준다.

    인자
        scn         scenario.load() 가 돌려준 시나리오 dict
        conditions  돌릴 조건 목록 (--only 로 줄였을 수 있음)
        cfg         config.load() 결과
        app_env     대상 앱에 넘길 환경 변수 (예: {"LOCK_MODE": "sync"})
        sql_log     DB 쿼리 기록을 켤지 (끄면 경합 증거는 없지만 타이밍 영향도 없다)
        on_event    진행 상황을 받을 함수 (모듈 설명의 이벤트 목록)
    반환
        RunResult (meta 의 out_dir, scenario_file 은 cli.py 가 채운다)
    오류
        EnvError, ScenarioError  — 어떤 경우든 끝나기 전에 환경을 내린다 (finally)
    """
    app_env = app_env or {}
    check_docker()                      # Docker 가 꺼져 있으면 여기서 바로 EnvError
    stack = Stack(cfg)

    started = datetime.now()
    t0 = time.time()
    results: list[ConditionResult] = []
    try:
        for cond in conditions:
            results.append(_run_condition(scn, cond, cfg, stack, app_env, sql_log, on_event))
    finally:
        # 정상 종료든 오류든 Ctrl+C 든 컨테이너를 남기지 않는다
        stack.down()

    meta = {
        "app_env": " ".join(f"{k}={v}" for k, v in app_env.items()) or "-",
        "sql_log": sql_log,
        "started": f"{started:%Y-%m-%d %H:%M}",
        "elapsed": f"{int(time.time() - t0)}초",
    }
    return RunResult(scenario=scn, meta=meta, conditions=results, verdict=verdict.judge(results, scn.get("expected_rejections")))


def _run_condition(scn: dict, cond: dict, cfg: Config, stack: Stack, app_env: dict,
                   sql_log: bool, on_event: OnEvent) -> ConditionResult:
    """조건 하나를 repeat 회 돌린다 (모듈 설명의 '한 조건의 진행 순서')."""
    on_event("condition_start", cond)
    names = stack.up(cond["servers"], app_env, scn["pool_total"], sql_log)
    ip_names = stack.server_ips()
    on_event("env_ready", cond, names)

    db = Db(**cfg.db)
    root = Db(**cfg.db_root) if sql_log else None     # 쿼리 기록을 끈 경우 root 연결도 필요 없다
    try:
        # 1) 예열: 기록하지 않는다
        for _ in range(scn["warmup_rounds"]):
            db.execute_all(scn["setup"])
            send_round(cfg.target, scn["request"], scn["concurrency"], cond["concurrent"], scn["jitter_ms"])

        # 2) 회차 반복
        rounds: list[dict] = []
        by_inv = {inv["name"]: 0 for inv in scn["invariants"]}
        first = None
        for k in range(1, scn["repeat"] + 1):
            db.execute_all(scn["setup"])                        # ① 초기화
            if root:
                root.clear_log()                                # ② 이 회차의 SQL 만 남기기 위해
            reqs = send_round(cfg.target, scn["request"],       # ③ 전송, 모든 응답 대기
                              scn["concurrency"], cond["concurrent"], scn["jitter_ms"])
            checks = db.check_invariants(scn["invariants"])     # ④ DB 로 채점
            observed = db.observe(scn["observe"])               # ⑤ 리포트용 값
            violated = [name for name, ok in checks if not ok]
            for name in violated:
                by_inv[name] += 1
            if violated and first is None:
                first = k
            rec = {"round": k, "violated": violated, "observed": observed, "requests": reqs,
                   "sql_rows": None, "races": None}
            if violated and root:                               # ⑥ 위반 회차만 경합을 찾는다
                rows = root.fetch_log()                         #    (통과 회차까지 읽으면 느리고 파일이 커진다)
                rec["sql_rows"] = rows
                rec["races"] = sqllog.races(sqllog.transactions(rows, ip_names))
            rounds.append(rec)
            on_event("round_done", cond, k, violated)
    finally:
        db.close()
        if root:
            root.close()

    result = ConditionResult(
        condition=cond,
        round_records=rounds,
        violations=sum(1 for r in rounds if r["violated"]),
        first_violation=first,
        by_invariant=by_inv,
        server_names=names,
        ip_names=ip_names,
        distribution=distribution(rounds, names),
    )
    on_event("condition_done", cond, result)
    return result


def distribution(round_records: list[dict], names: dict[str, str]) -> dict[str, int]:
    """서버 이름 → 처리한 요청 수. 연결 자체가 실패한 요청은 '실패'로 센다.

    nginx 가 요청을 서버들에 고르게 나눴는지 확인하는 용도다.
    한 서버에 몰렸다면 '서버 3대' 조건이 사실상 1대와 같아져 결과 해석이 달라진다.
    """
    cnt = Counter()
    for rec in round_records:
        for r in rec["requests"]:
            if r["server"]:
                cnt[names.get(r["server"], r["server"])] += 1
            else:
                # 응답에 서버 이름 헤더가 없는 앱(실제 서비스)이면 어느 서버였는지 알 수 없다
                cnt["실패" if r["status"] == 0 else "알 수 없음"] += 1
    return dict(cnt)

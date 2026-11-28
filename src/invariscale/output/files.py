"""결과 폴더에 파일을 저장한다. 리포트를 다시 확인하거나, 실험 결과를 보고서에 인용할 때 쓴다.

결과 폴더 구성 (예: results/stock_oversell-20261128-153012-sync/)
    report.txt      사람이 읽는 리포트 (report_txt.render 결과)
    summary.json    조건별 집계 + 판정 (기계가 읽는 요약. 회차별 상세는 빠짐)
    rounds.csv      회차마다 한 줄: 조건, 회차, 깨진 불변식, observe 값
    requests.csv    요청마다 한 줄: 처리 서버, 시각, 잠금 구간, 응답 (증거 원본)
    sql_log/        위반 회차의 DB 쿼리 기록 원본 (C3-r01.csv 등)
    scenario.yaml   이번 실행에 실제로 쓴 시나리오 (옵션으로 덮어쓴 값 포함 — 재현용)

CSV 는 utf-8-sig(BOM 포함)로 저장한다. 엑셀에서 열었을 때 한글이 깨지지 않게 하려는 것이다.
"""
from __future__ import annotations

import csv
import json
from dataclasses import asdict
from pathlib import Path

import yaml

from invariscale.model import RunResult

# requests.csv 의 열 순서 (sender.py 의 요청 기록 키)
REQUEST_COLUMNS = ["idx", "status", "server", "app_start_us", "app_end_us", "lock_enter_us", "lock_exit_us",
                   "client_send_us", "client_recv_us", "body", "error"]


def save(out: Path, result: RunResult, report_text: str) -> None:
    """결과 폴더 out 을 만들고 위 파일들을 모두 저장한다."""
    out.mkdir(parents=True, exist_ok=True)
    scn = result.scenario

    (out / "report.txt").write_text(report_text, encoding="utf-8")

    # 회차별 요약
    with open(out / "rounds.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["condition", "round", "violated", *[o["name"] for o in scn["observe"]]])
        for c in result.conditions:
            for r in c.round_records:
                w.writerow([c.id, r["round"], " | ".join(r["violated"]), *r["observed"].values()])

    # 요청별 원본 (server_name 은 호스트명을 app-1 같은 이름으로 바꾼 것)
    with open(out / "requests.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["condition", "round", "server_name", *REQUEST_COLUMNS])
        for c in result.conditions:
            for r in c.round_records:
                for q in r["requests"]:
                    w.writerow([c.id, r["round"], c.server_names.get(q["server"], ""),
                                *[q[k] for k in REQUEST_COLUMNS]])

    # 위반 회차의 DB 쿼리 기록 원본 (쿼리 기록을 켠 경우에만 있다)
    for c in result.conditions:
        for r in c.round_records:
            if r.get("sql_rows"):
                (out / "sql_log").mkdir(exist_ok=True)
                with open(out / "sql_log" / f"{c.id}-r{r['round']:02d}.csv", "w", newline="",
                          encoding="utf-8-sig") as f:
                    w = csv.writer(f)
                    w.writerow(["event_time", "conn", "user_host", "sql"])
                    w.writerows([(t.isoformat(), tid, host, sql) for t, tid, host, sql in r["sql_rows"]])

    (out / "summary.json").write_text(summary_json(result), encoding="utf-8")

    # 실제로 쓴 시나리오 — 이 파일만 있으면 같은 실험을 다시 돌릴 수 있다
    (out / "scenario.yaml").write_text(yaml.safe_dump(scn, allow_unicode=True, sort_keys=False), encoding="utf-8")


def summary_json(result: RunResult) -> str:
    """요약 JSON 문자열. summary.json 파일과 `--json` 화면 출력이 같은 내용을 쓴다.

    조건별 항목 이름은 예전 summary.json 과 같게 유지한다 (이전 실험 결과와 비교하기 위해).
    1단계에서 verdict(판정 종류 코드 등)가 추가됐다. CI 는 verdict.kind 로 분기하면 된다.
    """
    summary = {
        "scenario": result.scenario["name"],
        **result.meta,
        "conditions": {
            c.id: {
                "label": c.condition["label"],
                "ip_names": c.ip_names,
                "rounds": c.rounds,
                "violations": c.violations,
                "first_violation": c.first_violation,
                "by_invariant": c.by_invariant,
                "server_names": c.server_names,
                "distribution": c.distribution,
            }
            for c in result.conditions
        },
        "verdict": asdict(result.verdict),
    }
    return json.dumps(summary, ensure_ascii=False, indent=2)

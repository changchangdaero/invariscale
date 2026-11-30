"""① 결과 폴더에서 AI 에게 보여 줄 증거를 모은다.

결과 폴더(invariscale run 의 --out)에 남은 것만 쓴다 — 다시 실행하지 않는다.
    summary.json   판정(종류·원인·근거), 조건별 위반 수, 서버 IP → 이름
    scenario.yaml  규칙, 요청, 불변식
    rounds.csv     회차별 관찰값 (예: 주문 수량 10, 남은 재고 0)
    sql_log/       위반 회차의 DB 쿼리 기록 원본 → 경합 쌍을 다시 찾아 시간순 SQL 로 보여 준다
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from invariscale.engine import sqllog
from invariscale.errors import ScenarioError

TIMELINE_LINES = 40      # AI 에게 보여 줄 경합 SQL 최대 줄 수


@dataclass
class Evidence:
    """AI 에게 줄 증거 묶음."""

    scenario: dict
    verdict: dict
    conditions: dict                          # 조건 ID → {label, violations, rounds}
    observed: dict = field(default_factory=dict)   # 첫 위반 회차의 관찰값
    first_condition: str | None = None
    first_round: int | None = None
    contested_tables: list[str] = field(default_factory=list)   # 경합한 표 (읽고 쓴 표)
    written_tables: list[str] = field(default_factory=list)     # 경합 트랜잭션이 쓴 표 전부
    timeline: list[tuple] = field(default_factory=list)         # 경합 쌍 하나의 SQL 시간순


def load(result_dir: Path) -> Evidence:
    """결과 폴더를 읽어 Evidence 를 만든다. 필요한 파일이 없으면 ScenarioError."""
    for name in ("summary.json", "scenario.yaml"):
        if not (result_dir / name).exists():
            raise ScenarioError(f"결과 폴더에 {name} 이 없습니다: {result_dir}")
    summary = json.loads((result_dir / "summary.json").read_text(encoding="utf-8"))
    scn = yaml.safe_load((result_dir / "scenario.yaml").read_text(encoding="utf-8"))
    verdict = summary.get("verdict", {})
    conds = {cid: {"label": c.get("label", cid), "violations": c["violations"], "rounds": c["rounds"]}
             for cid, c in summary["conditions"].items()}
    ev = Evidence(scenario=scn, verdict=verdict, conditions=conds)
    if not verdict or verdict.get("kind") in ("pass", "invalid"):
        return ev                     # 고칠 것이 없음 (flow 가 알려 준다)

    first = (verdict.get("first_condition") or {}).get("id")
    ev.first_condition = first
    rounds = list(csv.DictReader(open(result_dir / "rounds.csv", encoding="utf-8-sig")))
    bad = [r for r in rounds if r["condition"] == first and r["violated"]]
    if bad:
        ev.first_round = int(bad[0]["round"])
        skip = {"condition", "round", "violated"}
        ev.observed = {k: v for k, v in bad[0].items() if k not in skip}

    # 경합 SQL: 첫 위반 조건에서 쿼리 기록이 있는 위반 회차들을 차례로 보며 경합 쌍을 찾는다
    # (한 명씩 조건에서 깨진 로직 오류는 경합이 없을 수 있다 — 그래도 동시 조건의 경합을 보여 주면 도움이 된다)
    order = [first] + [c for c in summary["conditions"] if c != first]
    for cid in order:
        ip_names = summary["conditions"][cid].get("ip_names", {})
        for f in sorted((result_dir / "sql_log").glob(f"{cid}-r*.csv")):
            rows = [(datetime.fromisoformat(r["event_time"]), int(r["conn"]), r["user_host"], r["sql"])
                    for r in csv.DictReader(open(f, encoding="utf-8-sig"))]
            races = sqllog.races(sqllog.transactions(rows, ip_names))
            if races:
                a, b, table = races[0]
                ev.contested_tables = sorted({t for _, _, t in races})
                ev.written_tables = sorted(set(a["writes"]) | set(b["writes"]))
                ev.timeline = sqllog.timeline(a, b, width=200)[:TIMELINE_LINES]
                return ev
    return ev

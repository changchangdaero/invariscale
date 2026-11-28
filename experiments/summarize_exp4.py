"""실험 4(재현율) 결과를 표 하나로 모은다.

동시 요청 2·5개는 results/exp4-repro/ 에서, 10개는 이전 실험(exp2-*, exp3-pay-*)에서 읽는다.
버전마다, 동시 요청 수마다 조건별 '위반 회차 / 전체 회차'와 95% 신뢰구간,
그리고 위반 회차에서 평균 몇 건이 성공했는지(재고는 성공 주문, 결제는 결제 기록)를 보여 준다.

실행 (저장소 폴더에서)
    python experiments/summarize_exp4.py
출력
    화면에 표, results/exp4-repro/summary.md 에 같은 표 (보고서에 붙여 넣기용)
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from invariscale.output.textutil import wilson

RESULTS = Path("results")

# (표에 쓸 이름, 동시 요청 수별 결과 폴더)
VERSIONS = [
    ("V1 잠금 없음",               {2: "exp4-repro/V1-none-c2", 5: "exp4-repro/V1-none-c5", 10: "exp2-none"}),
    ("V2 synchronized",           {2: "exp4-repro/V2-sync-c2", 5: "exp4-repro/V2-sync-c5", 10: "exp2-sync"}),
    ("V4 트랜잭션 안 synchronized", {2: "exp4-repro/V4-sync_in_tx-c2", 5: "exp4-repro/V4-sync_in_tx-c5",
                                   10: "exp2-sync_in_tx"}),
    ("P1 조회 후 저장",             {2: "exp4-repro/P1-none-c2", 5: "exp4-repro/P1-none-c5", 10: "exp3-pay-none"}),
    ("P2 synchronized",           {2: "exp4-repro/P2-sync-c2", 5: "exp4-repro/P2-sync-c5", 10: "exp3-pay-sync"}),
]

# 회차당 '성공 건수'로 볼 rounds.csv 의 열 (시나리오의 observe 이름)
SUCCESS_COLUMNS = ("성공 주문 수", "결제 기록 수")


def load(folder: Path):
    """summary.json 과 rounds.csv 를 읽어 {조건: (위반, 회차, 위반 회차의 평균 성공 건수)} 를 만든다."""
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    success: dict[str, list[int]] = {}
    with open(folder / "rounds.csv", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            col = next((c for c in SUCCESS_COLUMNS if c in row), None)
            if col and row["violated"]:
                success.setdefault(row["condition"], []).append(int(row[col]))
    out = {}
    for cid, c in summary["conditions"].items():
        s = success.get(cid, [])
        out[cid] = (c["violations"], c["rounds"], sum(s) / len(s) if s else None)
    return out


def cell(v: int, n: int, avg: float | None) -> str:
    """'12/30 (40%, 23~59%) 평균 2.1건' 모양의 칸."""
    lo, hi = wilson(v, n)
    text = f"{v}/{n} ({v / n * 100:.0f}%, {lo * 100:.0f}~{hi * 100:.0f}%)"
    if avg is not None:
        text += f" 평균 {avg:.1f}건"
    return text


def main() -> None:
    lines = ["| 버전 | 동시 요청 | C1 한 명씩·1대 | C2 동시·1대 | C3 동시·3대 |", "|---|---|---|---|---|"]
    for name, folders in VERSIONS:
        for n, rel in folders.items():
            folder = RESULTS / rel
            if not (folder / "summary.json").exists():
                lines.append(f"| {name} | {n} | (결과 없음) | | |")
                continue
            r = load(folder)
            cols = [cell(*r[c]) if c in r else "-" for c in ("C1", "C2", "C3")]
            lines.append(f"| {name} | {n} | " + " | ".join(cols) + " |")
    table = "\n".join(lines)
    print(table)
    (RESULTS / "exp4-repro").mkdir(parents=True, exist_ok=True)
    (RESULTS / "exp4-repro" / "summary.md").write_text(table + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

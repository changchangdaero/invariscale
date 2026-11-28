#!/usr/bin/env bash
# 실험 6-2: 도착 간격 — 동시 요청 2개를 0~J ms 로 흩으면 재현율이 어떻게 떨어지나
#
# 실험 6 에서 요청 10개는 100ms 로 흩어도 80~90% 가 재현됐다 (평균 간격 10ms ≈ 충돌 구간).
# 요청을 2개로 줄이면 "두 요청이 서로의 읽기~커밋 구간 안에 들어올 확률"만 남는다.
# J 가 클수록 실제 트래픽처럼 띄엄띄엄 들어오는 상황이다.
#   V2 synchronized → C3,  V1 잠금 없음 → C2,  J = 20, 50, 100, 200, 500 ms, 30회씩
#
# 실행: bash experiments/exp6b_jitter_pair.sh     결과: results/exp6-jitter/pair-*/ , pair-summary.md

set -u
export PYTHONIOENCODING=utf-8
OUT=results/exp6-jitter
mkdir -p "$OUT"
for j in 20 50 100 200 500; do
  invariscale run scenarios/stock_oversell.yaml --app-env LOCK_MODE=sync --only C3 --concurrency 2 --jitter $j --json --out "$OUT/pair-V2-sync-j$j" > /dev/null
  invariscale run scenarios/stock_oversell.yaml --app-env LOCK_MODE=none --only C2 --concurrency 2 --jitter $j --json --out "$OUT/pair-V1-none-j$j" > /dev/null
done
python - <<'PY'
import json
from pathlib import Path
from invariscale.output.textutil import wilson
out = Path("results/exp6-jitter"); js = [20, 50, 100, 200, 500]
lines = ["| 버전 (조건), 요청 2개 | " + " | ".join(f"J={j}ms" for j in js) + " |", "|---|" + "---|" * len(js)]
for title, key in [("V2 synchronized (C3)", "V2-sync"), ("V1 잠금 없음 (C2)", "V1-none")]:
    cells = []
    for j in js:
        f = out / f"pair-{key}-j{j}" / "summary.json"
        if not f.exists():
            cells.append("-"); continue
        c = next(iter(json.loads(f.read_text(encoding="utf-8"))["conditions"].values()))
        lo, hi = wilson(c["violations"], c["rounds"])
        cells.append(f"{c['violations']}/{c['rounds']} ({c['violations']/c['rounds']*100:.0f}%, {lo*100:.0f}~{hi*100:.0f})")
    lines.append(f"| {title} | " + " | ".join(cells) + " |")
t = "\n".join(lines); (out / "pair-summary.md").write_text(t + "\n", encoding="utf-8"); print(t)
PY

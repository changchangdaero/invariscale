#!/usr/bin/env bash
# 실험 6: 도착 간격 — 요청이 얼마나 가까이 몰려야 결함이 드러나나
#
# 왜 하나
#   실험 4에서 동시 요청을 2개로 줄여도 재현율이 100% 였다.
#   InvariScale 은 요청들을 장벽에서 같은 순간에 출발시키기 때문이다.
#   실제 트래픽은 요청이 조금씩 흩어져 들어온다. 그래서 같은 결함이 '가끔만' 터지고 QA 가 놓친다.
#   이 실험은 요청마다 0~J ms 무작위로 늦게 보내서, 흩어질수록 재현율이 어떻게 떨어지는지 잰다.
#     J = 0     : InvariScale 기본 (같은 순간 출발)
#     J 가 클수록 : 요청이 제각각 들어오는 실제 트래픽·부하 테스트에 가깝다
#
# 무엇을 돌리나 (결함이 처음 드러나는 조건만, 30회씩)
#   V2 synchronized   → C3 (서버 3대에서만 깨짐)
#   V1 잠금 없음        → C2
#   V4 트랜잭션 안 잠금  → C2
#   J = 0, 5, 10, 20, 50, 100 ms
#   1회 약 30~40초, 전체 약 12분
#
# 실행 (저장소 폴더에서):  bash experiments/exp6_jitter.sh
# 결과:  results/exp6-jitter/<버전>-j<J>/ , results/exp6-jitter/summary.md

set -u
export PYTHONIOENCODING=utf-8      # Windows 에서 파이썬 출력 한글이 cp949 로 저장되는 것을 막는다
OUT=results/exp6-jitter
mkdir -p "$OUT"

for j in 0 5 10 20 50 100; do
  invariscale run scenarios/stock_oversell.yaml --app-env LOCK_MODE=sync       --only C3 --jitter $j --json --out "$OUT/V2-sync-j$j"       > /dev/null
  invariscale run scenarios/stock_oversell.yaml --app-env LOCK_MODE=none       --only C2 --jitter $j --json --out "$OUT/V1-none-j$j"       > /dev/null
  invariscale run scenarios/stock_oversell.yaml --app-env LOCK_MODE=sync_in_tx --only C2 --jitter $j --json --out "$OUT/V4-sync_in_tx-j$j" > /dev/null
  echo "[$(date +%H:%M:%S)] J=$j 끝" >> "$OUT/run.log"
done

# 요약 표: 버전 × J, 칸 = 위반 회차 / 30 (재현율, 95% 신뢰구간)
python - <<'EOF'
import json
from pathlib import Path
from invariscale.output.textutil import wilson
out = Path("results/exp6-jitter")
js = [0, 5, 10, 20, 50, 100]
rows = [("V2 synchronized (C3)", "V2-sync"), ("V1 잠금 없음 (C2)", "V1-none"), ("V4 트랜잭션 안 (C2)", "V4-sync_in_tx")]
lines = ["| 버전 (조건) | " + " | ".join(f"J={j}ms" for j in js) + " |", "|---|" + "---|" * len(js)]
for title, key in rows:
    cells = []
    for j in js:
        f = out / f"{key}-j{j}" / "summary.json"
        if not f.exists():
            cells.append("-"); continue
        c = next(iter(json.loads(f.read_text(encoding="utf-8"))["conditions"].values()))
        lo, hi = wilson(c["violations"], c["rounds"])
        cells.append(f"{c['violations']}/{c['rounds']} ({c['violations'] / c['rounds'] * 100:.0f}%, {lo*100:.0f}~{hi*100:.0f})")
    lines.append(f"| {title} | " + " | ".join(cells) + " |")
table = "\n".join(lines)
(out / "summary.md").write_text(table + "\n", encoding="utf-8")
print(table)
EOF

# 요청 10개는 100ms 로 흩어도 대부분 재현된다. 요청 2개로 더 넓게 흩는 실험은 exp6b_jitter_pair.sh

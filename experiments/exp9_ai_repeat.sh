#!/usr/bin/env bash
# 실험 9-1: AI 시나리오 작성(invariscale new)은 매번 쓸 만한 결과를 내나
#
# 같은 규칙 한 줄로 시나리오를 5번씩 만든다 (재고, 결제 — 실험 8 과 같은 입력).
# 그리고 만든 시나리오마다 '판정이 갈리는' 대표 버전 두 개로 돌려 본다 (조건당 5회로 짧게):
#   재고: V2 synchronized → local_lock 이어야 함,  F1 조건부 UPDATE → pass 여야 함
#   결제: P2 synchronized → local_lock 이어야 함,  P3 유니크 제약 → pass 여야 함
#         (실험 8 에서 AI 시나리오가 payment_keys 를 지우지 않아 P3 가 '검사 무효'가 됐던 일이 다시 나오는지도 본다)
#
# 실행 (저장소 폴더에서, .env 에 OPENAI_API_KEY):  bash experiments/exp9_ai_repeat.sh    (약 45분)
# 결과: results/exp9-ai-repeat/ (scenarios/, new-*.log, run-*/, summary.md)

set -u
export PYTHONIOENCODING=utf-8
OUT=results/exp9-ai-repeat
mkdir -p "$OUT/scenarios"
N=5

for k in $(seq 1 $N); do
  invariscale new --rule "재고보다 많이 팔리면 안 된다" --api "POST /orders" --body '{"productId": 1}' \
    --yes --out "$OUT/scenarios/stock_$k.yaml" > "$OUT/new-stock-$k.log" 2>&1
  echo "[$(date +%H:%M:%S)] new stock $k 종료 코드 $?" >> "$OUT/run.log"
  invariscale new --rule "주문 하나에 결제는 한 번만 되어야 한다" --api "POST /payments" --body '{"orderId": 100, "amount": 10000}' \
    --yes --out "$OUT/scenarios/payment_$k.yaml" > "$OUT/new-payment-$k.log" 2>&1
  echo "[$(date +%H:%M:%S)] new payment $k 종료 코드 $?" >> "$OUT/run.log"
done

for k in $(seq 1 $N); do
  for v in "V2 LOCK_MODE=sync" "F1 LOCK_MODE=cond"; do
    set -- $v
    [ -f "$OUT/scenarios/stock_$k.yaml" ] && invariscale run "$OUT/scenarios/stock_$k.yaml" --app-env "$2" --repeat 5 --json \
      --out "$OUT/run-stock_$k-$1" > /dev/null 2>&1
  done
  for v in "P2 PAY_MODE=sync" "P3 PAY_MODE=unique"; do
    set -- $v
    [ -f "$OUT/scenarios/payment_$k.yaml" ] && invariscale run "$OUT/scenarios/payment_$k.yaml" --app-env "$2" --repeat 5 --json \
      --out "$OUT/run-payment_$k-$1" > /dev/null 2>&1
  done
  echo "[$(date +%H:%M:%S)] run $k 끝" >> "$OUT/run.log"
done

python - <<'PY'
import json, re
from pathlib import Path
import yaml
out = Path("results/exp9-ai-repeat")
expect = {"V2": "local_lock", "F1": "pass", "P2": "local_lock", "P3": "pass"}
lines = ["| 시나리오 | 작성 시도 | 토큰(입/출) | 첫 불변식 | setup 이 지우는 표 | 대표 버전 판정 |", "|---|---|---|---|---|---|"]
for kind, vers in (("stock", ("V2", "F1")), ("payment", ("P2", "P3"))):
    for k in range(1, 6):
        f = out / "scenarios" / f"{kind}_{k}.yaml"
        if not f.exists():
            lines.append(f"| {kind}_{k} | 실패 (점검 통과 못 함) | | | | |"); continue
        s = yaml.safe_load(f.read_text(encoding="utf-8"))
        g = s.get("generated", {})
        first = " ".join(s["invariants"][0]["sql"].split())
        cleared = sorted({m.lower() for m in re.findall(r"delete\s+from\s+`?(\w+)", " ".join(s["setup"]), re.I)})
        res = []
        for v in vers:
            p = out / f"run-{kind}_{k}-{v}" / "summary.json"
            kd = json.loads(p.read_text(encoding="utf-8"))["verdict"]["kind"] if p.exists() else "-"
            res.append(f"{v} {kd} {'✓' if kd == expect[v] else '✗'}")
        tok = g.get("tokens", {})
        lines.append(f"| {kind}_{k} | {g.get('attempts')} | {tok.get('input')}/{tok.get('output')} | `{first}` | {', '.join(cleared)} | {' · '.join(res)} |")
t = "\n".join(lines); (out / "summary.md").write_text(t + "\n", encoding="utf-8"); print(t)
PY

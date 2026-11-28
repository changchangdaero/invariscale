#!/usr/bin/env bash
# 실험 8: AI 가 쓴 시나리오로 8개 버전을 돌려도 수작업 시나리오와 같은 판정이 나오나
#
# 시나리오 (invariscale new 로 규칙 한 줄씩 넣어 만듦, 모델 gpt-5.5, 둘 다 1번째 작성에서 자동 점검 4/4 통과)
#   scenarios/stock_oversell_ai.yaml     규칙: "재고보다 많이 팔리면 안 된다"
#   scenarios/order_double_payment.yaml  규칙: "주문 하나에 결제는 한 번만 되어야 한다"
# 비교 대상: 같은 8개 버전을 수작업 시나리오로 돌린 결과 (exp2-*, exp3-pay-*)
#
# 실행 (저장소 폴더에서):  bash experiments/exp8_ai_scenarios.sh      (약 16분)
# 결과:  results/exp8-ai/<버전>/ , results/exp8-ai/summary.md

set -u
export PYTHONIOENCODING=utf-8
OUT=results/exp8-ai
mkdir -p "$OUT"
docker compose build app > "$OUT/build.log" 2>&1 || { echo "이미지 빌드 실패"; exit 2; }

run() {   # run <이름> <시나리오> <앱 환경>
  invariscale run "$2" --app-env "$3" --json --out "$OUT/$1" > /dev/null
  echo "[$(date +%H:%M:%S)] $1 끝" >> "$OUT/run.log"
}
S=scenarios/stock_oversell_ai.yaml
P=scenarios/order_double_payment.yaml
run V1-none       $S LOCK_MODE=none
run V2-sync       $S LOCK_MODE=sync
run V3-static     $S LOCK_MODE=static
run V4-sync_in_tx $S LOCK_MODE=sync_in_tx
run F1-cond       $S LOCK_MODE=cond
run P1-none       $P PAY_MODE=none
run P2-sync       $P PAY_MODE=sync
run P3-unique     $P PAY_MODE=unique

python - <<'PY'
import json
from pathlib import Path
out = Path("results/exp8-ai")
hand = {"V1-none": "exp2-none", "V2-sync": "exp2-sync", "V3-static": "exp2-static", "V4-sync_in_tx": "exp2-sync_in_tx",
        "F1-cond": "exp2-cond", "P1-none": "exp3-pay-none", "P2-sync": "exp3-pay-sync", "P3-unique": "exp3-pay-unique"}
expected = {"V1-none": "no_guard", "V2-sync": "local_lock", "V3-static": "local_lock", "V4-sync_in_tx": "early_release",
            "F1-cond": "pass", "P1-none": "no_guard", "P2-sync": "local_lock", "P3-unique": "pass"}
def counts(p):
    s = json.loads((p / "summary.json").read_text(encoding="utf-8"))
    return "/".join(str(s["conditions"][c]["violations"]) for c in ("C1", "C2", "C3")), s.get("verdict", {}).get("kind", "-")
lines = ["| 버전 | 정답 | AI 시나리오 위반 C1/C2/C3 | AI 판정 | 수작업 위반 C1/C2/C3 | 일치 |", "|---|---|---|---|---|---|"]
ok = 0
for name, want in expected.items():
    a, kind = counts(out / name)
    h, _ = counts(Path("results") / hand[name])
    hit = kind == want
    ok += hit
    lines.append(f"| {name} | {want} | {a} | {kind} | {h} | {'✓' if hit else '✗'} |")
lines.append(f"\n판정 일치: {ok}/{len(expected)}")
t = "\n".join(lines); (out / "summary.md").write_text(t + "\n", encoding="utf-8"); print(t)
PY

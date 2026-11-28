#!/usr/bin/env bash
# 실험 7: 잠금 헤더 없이도 원인을 맞게 가리나 — 실제 서비스 앱과 같은 조건
#
# 왜 하나
#   예전 판정은 "막는 장치 없음(V1)"과 "잠금이 커밋 전에 풀림(V4)"을 가를 때,
#   우리 실험용 앱만 보내는 응답 헤더(잠금 들어간/나온 시각)를 썼다. 실제 앱에는 이 헤더가 없다.
#   지금 판정(verdict.py)은 DB 쿼리 기록의 읽기·쓰기·커밋 순서로 먼저 가른다.
#   이 실험은 앱이 잠금 헤더를 아예 안 보내게(LOCK_HEADERS=false) 하고 8개 버전을 다시 돌려,
#   판정이 미리 정한 답과 같은지 확인한다.
#
# 실행 (저장소 폴더에서):  bash experiments/exp7_no_headers.sh      (약 16분)
# 결과:  results/exp7-no-headers/<버전>/ , results/exp7-no-headers/summary.md

set -u
export PYTHONIOENCODING=utf-8
OUT=results/exp7-no-headers
mkdir -p "$OUT"

# 헤더 설정을 바꿨으므로 앱 이미지를 새로 만든다 (처음 한 번)
docker compose build app > "$OUT/build.log" 2>&1 || { echo "이미지 빌드 실패 ($OUT/build.log)"; exit 2; }

run() {   # run <이름> <시나리오> <앱 환경>
  invariscale run "$2" --app-env "$3" --app-env LOCK_HEADERS=false --json --out "$OUT/$1" > /dev/null
  echo "[$(date +%H:%M:%S)] $1 끝" >> "$OUT/run.log"
}
run V1-none       scenarios/stock_oversell.yaml    LOCK_MODE=none
run V2-sync       scenarios/stock_oversell.yaml    LOCK_MODE=sync
run V3-static     scenarios/stock_oversell.yaml    LOCK_MODE=static
run V4-sync_in_tx scenarios/stock_oversell.yaml    LOCK_MODE=sync_in_tx
run F1-cond       scenarios/stock_oversell.yaml    LOCK_MODE=cond
run P1-none       scenarios/duplicate_payment.yaml PAY_MODE=none
run P2-sync       scenarios/duplicate_payment.yaml PAY_MODE=sync
run P3-unique     scenarios/duplicate_payment.yaml PAY_MODE=unique

# 요약: 버전마다 미리 정한 답 vs 헤더 없이 나온 판정
python - <<'EOF'
import json
from pathlib import Path
out = Path("results/exp7-no-headers")
expected = {"V1-none": "no_guard", "V2-sync": "local_lock", "V3-static": "local_lock",
            "V4-sync_in_tx": "early_release", "F1-cond": "pass",
            "P1-none": "no_guard", "P2-sync": "local_lock", "P3-unique": "pass"}
lines = ["| 버전 | 미리 정한 답 | 헤더 없이 나온 판정 | 일치 | 근거 |", "|---|---|---|---|---|"]
ok = 0
for name, want in expected.items():
    f = out / name / "summary.json"
    if not f.exists():
        lines.append(f"| {name} | {want} | (결과 없음) | | |"); continue
    v = json.loads(f.read_text(encoding="utf-8"))["verdict"]
    hit = v["kind"] == want
    ok += hit
    lines.append(f"| {name} | {want} | {v['kind']} | {'✓' if hit else '✗'} | {v['basis']} |")
lines.append(f"\n일치: {ok}/{len(expected)}")
t = "\n".join(lines)
(out / "summary.md").write_text(t + "\n", encoding="utf-8")
print(t)
EOF

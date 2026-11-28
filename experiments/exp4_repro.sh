#!/usr/bin/env bash
# 실험 4: 재현율 — 동시 요청 수를 줄이면 결함이 몇 번 중에 몇 번 잡히나
#
# 왜 하나
#   지금까지는 동시 요청 10개로 돌려서 결과가 0/30 아니면 30/30 이었다.
#   그래서 "몇 번 돌려야 잡히나"에 답할 수 없었다.
#   동시 요청 수를 2·5개로 줄이면 충돌 기회가 줄어 중간 재현율이 나올 수 있다.
#
# 무엇을 돌리나
#   결함 버전 5개 × 동시 요청 2개·5개 (10개는 이미 있는 exp2·exp3 결과를 쓴다)
#     재고 V1(none), V2(sync), V4(sync_in_tx) / 결제 P1(none), P2(sync)
#   정상 버전(F1, P3)은 10개에서도 0/30 이었으므로 생략한다.
#   각 실행은 조건 3개 × 30회. 1회 약 1~2분, 전체 약 20~25분.
#
# 실행 (저장소 폴더에서)
#   bash experiments/exp4_repro.sh
# 결과
#   results/exp4-repro/<버전>-c<동시 요청 수>/   (각 폴더에 report.txt, summary.json …)
#   results/exp4-repro/run.log                    (진행 기록)

set -u
OUT=results/exp4-repro
mkdir -p "$OUT"

run() {   # run <이름> <시나리오> <앱 환경> <동시 요청 수>
  local name=$1 scn=$2 env=$3 n=$4
  echo "[$(date +%H:%M:%S)] $name c$n 시작" >> "$OUT/run.log"
  invariscale run "$scn" --app-env "$env" --concurrency "$n" --out "$OUT/$name-c$n" --json > "$OUT/$name-c$n.json"
  # 종료 코드 1(위반 발견)은 정상 결과다. 2·3 만 문제로 기록한다.
  local code=$?
  echo "[$(date +%H:%M:%S)] $name c$n 끝 (종료 코드 $code)" >> "$OUT/run.log"
}

for n in 2 5; do
  run V1-none       scenarios/stock_oversell.yaml    LOCK_MODE=none       "$n"
  run V2-sync       scenarios/stock_oversell.yaml    LOCK_MODE=sync       "$n"
  run V4-sync_in_tx scenarios/stock_oversell.yaml    LOCK_MODE=sync_in_tx "$n"
  run P1-none       scenarios/duplicate_payment.yaml PAY_MODE=none        "$n"
  run P2-sync       scenarios/duplicate_payment.yaml PAY_MODE=sync        "$n"
done
echo "[$(date +%H:%M:%S)] 전체 끝" >> "$OUT/run.log"

#!/usr/bin/env bash
# 실험 10: 실제 앱(Shopizer)에 '개발자가 흔히 하는 잘못된 수정'을 넣으면 InvariScale 은 무엇을 보나
#
# 왜 하나
#   A1 에서 Shopizer 결함은 C2(동시·1대)·C1(한 명씩)부터 깨졌다. 즉 실제 앱에서 'C3 에서만 깨지는' 결함,
#   이 연구의 핵심 대상은 아직 보이지 못했다. 그래서 A1 결함을 실무에서 흔한 방식으로 고친다:
#     ① 재고 부족이면 예외 (주석 처리돼 있던 throw 를 살림)
#     ② 주문 처리를 트랜잭션으로 묶음 (@Transactional(rollbackFor = ServiceException))
#     ③ 결제 API 메서드에 synchronized  ← 서버 1대에서는 완벽, 여러 대에서는 서버마다 따로 잠금
#   기대: C1·C2 통과, C3 에서만 위반 → '서버별 잠금 의심'.
#   이것은 연구자가 넣은 수정이므로 논문에는 '실제 앱에 실무형 잘못된 수정을 적용한 시나리오'로 적는다.
#   또한 invariscale fix 의 재검증 단계 관점에서는 '빌드는 되지만 결함이 남은 수정안'을 거부하는 사례가 된다.
#
# 실행 (이 폴더에서):  bash exp10_sync_fix.sh      (약 20분)
# 결과: results/exp10-sync-fix/{S1,S2}/ , summary.md
set -u
export PYTHONIOENCODING=utf-8
cd "$(dirname "$0")"
OUT=results/exp10-sync-fix
TAG=3.2.0-syncfix
mkdir -p "$OUT"

# 소스를 기준선으로 되돌린 뒤 잘못된 수정(naive_sync_fix.patch)만 적용하고 이미지를 만든다
git -C .src checkout -q -- .
git -C .src apply ../naive_sync_fix.patch
FIX_TAG=$TAG bash build_fix.sh > "$OUT/build.log" 2>&1 || { echo "빌드 실패 (build.log)"; exit 2; }
echo "[$(date +%H:%M:%S)] 이미지 $TAG 빌드" >> "$OUT/run.log"

invariscale run scenarios/shopizer_checkout.yaml   --app-env SHOPIZER_IMAGE=invariscale/shopizer:$TAG --out "$OUT/S1" > "$OUT/S1.log" 2>&1
echo "[$(date +%H:%M:%S)] S1 종료 코드 $?" >> "$OUT/run.log"
invariscale run scenarios/shopizer_cart_first.yaml --app-env SHOPIZER_IMAGE=invariscale/shopizer:$TAG --out "$OUT/S2" > "$OUT/S2.log" 2>&1
echo "[$(date +%H:%M:%S)] S2 종료 코드 $?" >> "$OUT/run.log"

# 다음 실험을 위해 소스를 기준선으로 되돌린다
git -C .src checkout -q -- .

python - <<'PY'
import csv, json
from collections import Counter
from pathlib import Path
out = Path("results/exp10-sync-fix")
lines = ["| 시나리오 | C1 | C2 | C3 | 판정 | 회차당 판매 (C1/C2/C3, 최빈값) |", "|---|---|---|---|---|---|"]
for s, name in (("S1", "바로 결제"), ("S2", "담아 두고 결제")):
    p = out / s / "summary.json"
    if not p.exists():
        lines.append(f"| {s} {name} | - | - | - | 실행 실패 | |"); continue
    sm = json.loads(p.read_text(encoding="utf-8"))
    v = [f"{sm['conditions'][c]['violations']}/{sm['conditions'][c]['rounds']}" for c in ("C1", "C2", "C3")]
    rows = list(csv.DictReader(open(out / s / "rounds.csv", encoding="utf-8-sig")))
    sold = [Counter(r["이번 회차 주문 수량"] for r in rows if r["condition"] == c).most_common(1)[0][0] for c in ("C1", "C2", "C3")]
    lines.append(f"| {s} {name} | {v[0]} | {v[1]} | {v[2]} | {sm['verdict']['kind']} | {'/'.join(sold)} |")
t = "\n".join(lines); (out / "summary.md").write_text(t + "\n", encoding="utf-8"); print(t)
PY

#!/usr/bin/env bash
# 실험 9-2: AI 수정안(invariscale fix)은 매번 쓸 만한 결과를 내나 — Shopizer 로 3번 반복
#
# 매번: ① invariscale fix (A1-보강 결과 + Shopizer 소스, 확인 명령 = 이미지 빌드)
#       ② 수정안 이미지로 '담아 두고 나중에 결제' 시나리오 재검증 (조건당 10회)
#          — 이 시나리오의 C1 은 로직 결함, C2·C3 은 동시성 결함을 함께 드러내므로 둘 다 고쳐졌는지 한 번에 본다
# 수정안이 매번 다를 수 있으므로, 회차마다 patch 와 재검증 결과를 따로 남긴다.
#
# 실행 (이 폴더에서):  bash exp9b_fix_repeat.sh      (약 40분)
# 결과: results/exp9b-fix-repeat/ (k 번째: fix-k.log, patch-k.patch, verify-k/), summary.md

set -u
export PYTHONIOENCODING=utf-8
cd "$(dirname "$0")"
OUT=results/exp9b-fix-repeat
mkdir -p "$OUT"
N=3

for k in $(seq 1 $N); do
  before=$(ls -d results/a1-cart-first/fix-* 2>/dev/null | sort | tail -1)
  invariscale fix results/a1-cart-first --source .src --check "bash build_fix.sh" > "$OUT/fix-$k.log" 2>&1
  code=$?
  after=$(ls -d results/a1-cart-first/fix-* 2>/dev/null | sort | tail -1)
  echo "[$(date +%H:%M:%S)] fix $k 종료 코드 $code ($after)" >> "$OUT/run.log"
  if [ $code -eq 0 ] && [ "$after" != "$before" ] && [ -f "$after/fix.patch" ]; then
    cp "$after/fix.patch" "$OUT/patch-$k.patch"
    cp "$after/usage.json" "$OUT/usage-$k.json"
    invariscale run scenarios/shopizer_cart_first.yaml --app-env SHOPIZER_IMAGE=invariscale/shopizer:3.2.0-aifix \
      --repeat 10 --json --out "$OUT/verify-$k" > /dev/null 2>&1
    echo "[$(date +%H:%M:%S)] verify $k 끝" >> "$OUT/run.log"
  fi
done

python - <<'PY'
import json, re
from pathlib import Path
out = Path("results/exp9b-fix-repeat")
lines = ["| 회차 | 수정안 | AI 호출 | 바꾼 방식 | 바꾼 파일 | 재검증 위반 C1/C2/C3 | 판정 |", "|---|---|---|---|---|---|---|"]
for k in (1, 2, 3):
    p = out / f"patch-{k}.patch"
    if not p.exists():
        lines.append(f"| {k} | 확인 통과 못 함 | | | | | |"); continue
    text = p.read_text(encoding="utf-8")
    files = sorted({Path(f).name for f in re.findall(r"^\+\+\+ b/(\S+)", text, re.M)})
    added = "\n".join(l for l in text.splitlines() if l.startswith("+"))
    how = []
    if re.search(r"update\s+\w+.*set.*where.*>=", added, re.I | re.S): how.append("조건부 UPDATE")
    if re.search(r"PESSIMISTIC|for update|LockModeType", added, re.I): how.append("행 잠금")
    if re.search(r"synchronized|ReentrantLock", added): how.append("JVM 잠금(원칙 위반)")
    use = json.loads((out / f"usage-{k}.json").read_text(encoding="utf-8"))
    s = out / f"verify-{k}" / "summary.json"
    if s.exists():
        sm = json.loads(s.read_text(encoding="utf-8"))
        viol = "/".join(str(sm["conditions"][c]["violations"]) for c in ("C1", "C2", "C3"))
        kind = sm["verdict"]["kind"]
    else:
        viol, kind = "-", "-"
    lines.append(f"| {k} | 통과 | {use['calls']} (입력 {use['input_tokens']:,}) | {', '.join(how) or '기타'} | {', '.join(files)} | {viol} | {kind} |")
t = "\n".join(lines); (out / "summary.md").write_text(t + "\n", encoding="utf-8"); print(t)
PY

#!/usr/bin/env bash
# invariscale fix 의 확인 명령: 소스(.src)에 적용된 수정안으로 Shopizer 이미지를 만든다.
#   invariscale fix results/… --source .src --check "bash build_fix.sh"
# 성공하면 invariscale/shopizer:3.2.0-aifix 이미지가 생긴다 (FIX_TAG 로 태그를 바꿀 수 있다 — 실험 10 은 3.2.0-syncfix). 컴파일 오류가 나면 실패(0 아님) — 그 출력이 AI 에 되돌아간다.
set -euo pipefail
cd "$(dirname "$0")"
rm -rf image/fix-src && mkdir -p image/fix-src
# 실험 기준선(커밋) 이후 바뀐 .java 파일만 (= AI 수정안이 건드린 파일)
changed=$(git -C .src diff --name-only HEAD -- '*.java')
if [ -z "$changed" ]; then echo "바뀐 .java 파일이 없습니다"; exit 1; fi
for f in $changed; do
  # 모듈/src/main/java/… → fix-src/모듈/…  (컴파일러는 package 선언으로 위치를 정하므로 경로는 모듈만 맞으면 된다)
  module=${f%%/*}
  mkdir -p "image/fix-src/$module"
  cp ".src/$f" "image/fix-src/$module/"
done
echo "바뀐 파일: $changed"
docker build -q -f image/Dockerfile.fix -t "invariscale/shopizer:${FIX_TAG:-3.2.0-aifix}" image 2>&1 | tail -40

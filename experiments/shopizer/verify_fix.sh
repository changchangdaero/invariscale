#!/usr/bin/env bash
# invariscale fix 가 낸 수정안을 재검증한다: 수정안을 적용한 이미지(invariscale/shopizer:3.2.0-aifix)로
# 처음과 같은 두 시나리오를 다시 돌린다. 위반이 사라져야 수정안이 맞은 것이다.
#   bash verify_fix.sh            (이 폴더에서, build_fix.sh 로 이미지를 만든 뒤)
set -u
export PYTHONIOENCODING=utf-8
cd "$(dirname "$0")"
for s in shopizer_checkout shopizer_cart_first; do
  invariscale run scenarios/$s.yaml --app-env SHOPIZER_IMAGE=invariscale/shopizer:3.2.0-aifix --out results/a1-aifix-$s
  echo "== $s 종료 코드 $?"
done

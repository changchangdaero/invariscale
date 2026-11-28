#!/usr/bin/env bash
# 실험 5: 기존 방법 비교 — 같은 결함 버전을 현업이 쓰는 방법으로 돌리면 어떻게 나오나
#
# 비교 대상
#   A. JUnit 동시성 테스트 (target-app/src/test/…ConcurrencyTest.java)
#      스레드 10개를 동시에 출발시키고 DB 로 확인. 서버(JVM) 1대 안에서 돈다. 30번 반복.
#   B. k6 부하 테스트 (experiments/k6/orders.js)
#      서버 3대에 가상 사용자 10명이 20초 동안 주문. 응답 코드와 실패율만 본다.
#   C. InvariScale — 이미 있는 결과(exp2-*, exp3-pay-*)를 쓴다.
#
# 실행 (저장소 폴더에서, Docker 가 켜져 있어야 함)
#   bash experiments/exp5_baselines.sh
# 결과
#   results/exp5-baselines/junit-<버전>.txt      JUnit 30번 중 통과/실패 수
#   results/exp5-baselines/k6-<버전>.txt         k6 요약 + 끝난 뒤 DB 상태
#   results/exp5-baselines/summary.md            한 장 요약
# 시간: 약 10~15분 (처음에는 Gradle 의존성을 받느라 더 걸린다)

set -u
export PYTHONIOENCODING=utf-8      # Windows 에서 파이썬 출력 한글이 cp949 로 저장되는 것을 막는다
OUT=results/exp5-baselines
mkdir -p "$OUT"
SRC="$(pwd -W 2>/dev/null || pwd)/target-app"     # Windows(Git Bash)에서는 C:/… 경로가 필요하다
export MSYS_NO_PATHCONV=1                           # Git Bash 가 /src 같은 경로를 바꾸지 않게

mysql_q() {   # 검사용 MySQL 에 SQL 한 줄 실행 (결과만 출력)
  docker exec invariscale-mysql-1 mysql -ushop -pshop shop -N -e "$1" 2>/dev/null
}

wait_healthy() {   # 컨테이너가 healthy 가 될 때까지 대기
  for _ in $(seq 1 60); do
    [ "$(docker inspect -f '{{.State.Health.Status}}' "$1" 2>/dev/null)" = healthy ] && return 0
    sleep 2
  done
  echo "$1 준비 실패" >&2; return 1
}

# ── A. JUnit 동시성 테스트 ─────────────────────────────────────────────
# MySQL 만 띄우고, 테스트는 Gradle 컨테이너 안에서 돌린다 (로컬에 Java·Gradle 이 없어도 되게).
# 연결 풀은 30 (InvariScale 의 서버 1대 조건과 같게).
docker compose down -v --remove-orphans >/dev/null 2>&1
docker compose up -d mysql >/dev/null 2>&1
wait_healthy invariscale-mysql-1 || exit 2

junit() {   # junit <버전 이름> <환경 변수> <테스트 클래스>
  local name=$1 env=$2 cls=$3
  rm -rf target-app/build/test-results
  docker run --rm --network invariscale_default -v "$SRC:/src" -v invariscale-gradle-cache:/home/gradle/.gradle \
    -w /src -e "$env" -e POOL_SIZE=30 -e DB_URL=jdbc:mysql://mysql:3306/shop \
    gradle:8.14-jdk17 gradle test --no-daemon -q --tests "$cls" > "$OUT/junit-$name.log" 2>&1
  # 테스트 결과 XML 에서 반복 30번 중 실패 수를 센다
  python - "$name" "$env" > "$OUT/junit-$name.txt" <<'EOF'
import sys, glob, xml.etree.ElementTree as ET
name, env = sys.argv[1], sys.argv[2]
tests = fails = 0
first_msg = ""
for f in glob.glob("target-app/build/test-results/test/*.xml"):
    for tc in ET.parse(f).getroot().iter("testcase"):
        tests += 1
        fail = tc.find("failure")
        if fail is not None:
            fails += 1
            first_msg = first_msg or (fail.get("message") or "").splitlines()[0]
print(f"{name}\t{env}\tJUnit 실패 {fails}/{tests}\t{'통과' if fails == 0 else '실패'}\t{first_msg}")
EOF
  cat "$OUT/junit-$name.txt"
}

junit V1-none        LOCK_MODE=none       OrderConcurrencyTest
junit V2-sync        LOCK_MODE=sync       OrderConcurrencyTest
junit V3-static      LOCK_MODE=static     OrderConcurrencyTest
junit V4-sync_in_tx  LOCK_MODE=sync_in_tx OrderConcurrencyTest
junit F1-cond        LOCK_MODE=cond       OrderConcurrencyTest
junit P1-none        PAY_MODE=none        PaymentConcurrencyTest
junit P2-sync        PAY_MODE=sync        PaymentConcurrencyTest
junit P3-unique      PAY_MODE=unique      PaymentConcurrencyTest

# ── B. k6 부하 테스트 (서버 3대) ──────────────────────────────────────
# 재고 100개에서 시작해 20초 동안 주문을 보낸다. 끝난 뒤 DB 를 조회해
# "팔린 수 ≤ 100" 과 "100 − 팔린 수 = 남은 재고" 가 지켜졌는지 확인한다 (k6 자신은 이걸 보지 않는다).
k6run() {   # k6run <버전 이름> <LOCK_MODE>
  local name=$1 mode=$2
  docker compose down -v --remove-orphans >/dev/null 2>&1
  LOCK_MODE=$mode POOL_SIZE=10 SQL_LOG=0 docker compose up -d --scale app=3 >/dev/null 2>&1
  wait_healthy invariscale-nginx-1 2>/dev/null || sleep 20     # nginx 는 healthcheck 가 없어 잠시 기다린다
  for _ in $(seq 1 60); do curl -s -m 2 localhost:18080/health >/dev/null && break; sleep 2; done
  mysql_q "DELETE FROM orders; UPDATE stock SET qty = 100 WHERE product_id = 1;"

  docker run --rm --network invariscale_default -v "$(pwd -W 2>/dev/null || pwd)/experiments/k6:/k6" \
    -e BASE=http://nginx:80 grafana/k6:0.54.0 run --quiet /k6/orders.js > "$OUT/k6-$name.txt" 2>&1
  local code=$?

  local sold qty
  sold=$(mysql_q "SELECT COUNT(*) FROM orders WHERE product_id = 1 AND status = 'COMPLETED'")
  qty=$(mysql_q "SELECT qty FROM stock WHERE product_id = 1")
  {
    echo
    echo "── k6 종료 코드: $code ($([ $code -eq 0 ] && echo '합격 기준 통과' || echo '합격 기준 실패'))"
    echo "── 끝난 뒤 DB (k6 는 보지 않는 부분)"
    echo "   처음 재고 100, 성공 주문 $sold, 남은 재고 $qty"
    echo "   팔린 수 ≤ 100 : $([ "$sold" -le 100 ] && echo 지켜짐 || echo 위반)"
    echo "   100 − 팔린 수 = 남은 재고 : $([ $((100 - sold)) -eq "$qty" ] && echo 지켜짐 || echo "위반 (차이 $((100 - sold - qty)))")"
  } >> "$OUT/k6-$name.txt"
  printf "%s\tk6 종료 코드 %s\t성공 주문 %s / 남은 재고 %s\n" "$name" "$code" "$sold" "$qty"
}

k6run V2-sync sync
k6run F1-cond cond
docker compose down -v --remove-orphans >/dev/null 2>&1

# ── 요약 ──────────────────────────────────────────────────────────────
{
  echo "## A. JUnit 동시성 테스트 (서버 1대, 30번 반복)"
  echo
  echo "| 버전 | 환경 | 결과 | 판정 | 첫 실패 메시지 |"
  echo "|---|---|---|---|---|"
  cat "$OUT"/junit-*.txt | awk -F'\t' '{printf "| %s | %s | %s | %s | %s |\n", $1, $2, $3, $4, $5}'
  echo
  echo "## B. k6 부하 테스트 (서버 3대, 10명 × 20초, 재고 100)"
  for f in "$OUT"/k6-*.txt; do echo; echo "### $(basename "$f" .txt)"; echo '```'; grep -E "checks|http_req_failed|http_reqs|종료 코드|처음 재고|팔린 수|남은 재고" "$f"; echo '```'; done
} > "$OUT/summary.md"
echo "요약: $OUT/summary.md"

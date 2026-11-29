#!/usr/bin/env bash
# 실험 A1 준비: Shopizer 를 한 번 띄워 표·기본 데이터를 만들고, 시험용 상품과 결제 수단을 등록한다.
# 앱 코드는 고치지 않는다. 모두 Shopizer 의 공개 관리자 API 로 한다.
#   bash init.sh          (이 폴더에서, 처음 한 번)
# 이후 invariscale 은 keep_db = true 라서 이 DB 를 조건 사이에 재사용한다.
set -eu
docker compose up -d --scale app=1
echo "Shopizer 준비 기다리는 중 (1~2분)…"
until curl -sf http://127.0.0.1:28080/actuator/health > /dev/null; do sleep 5; done
API=http://127.0.0.1:28080/api/v1
# 1) 관리자 로그인 (Shopizer 기본 관리자 계정)
TOKEN=$(curl -s -X POST -H 'Content-Type: application/json' \
  -d '{"username":"admin@shopizer.com","password":"password"}' $API/private/login | python -c "import sys,json;print(json.load(sys.stdin)['token'])")
# 2) 시험용 상품: SKU IS-1, 재고 1, 10달러
curl -s -o /dev/null -w "상품 등록 %{http_code}\n" -X POST -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"sku":"IS-1","available":true,"visible":true,"price":10,"quantity":1,"productShipeable":false,"descriptions":[{"language":"en","name":"InvariScale test item","friendlyUrl":"is-test-item"}],"inventory":{"quantity":1,"price":{"defaultPrice":true,"price":10}}}' \
  "$API/private/product?store=DEFAULT"
# 3) 결제 수단: 무통장(moneyorder) 활성화 — 기본 상태에서는 결제 수단이 없어 주문이 실패한다
curl -s -o /dev/null -w "결제 수단 등록 %{http_code}\n" -X POST -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"code":"moneyorder","active":true,"defaultSelected":true,"integrationKeys":{"address":"InvariScale test"}}' \
  "$API/private/modules/payment?store=DEFAULT"
docker compose down --remove-orphans      # 볼륨(DB)은 남긴다

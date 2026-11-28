-- 실험용 DB 초기 구조. MySQL 컨테이너가 처음 만들어질 때 한 번 실행된다 (docker-compose.yml 의 volumes).
-- invariscale 은 조건마다 DB 를 지우고(down -v) 새로 만들므로, 모든 조건이 이 상태에서 시작한다.
-- 매 회차의 초기 상태(재고 1 등)는 여기가 아니라 시나리오 파일의 setup 이 만든다.

-- 상품별 재고. 재고 시나리오는 1번 상품의 재고를 매 회차 1로 되돌린다.
CREATE TABLE stock (
  product_id BIGINT PRIMARY KEY,
  qty        INT NOT NULL
);

-- 주문. 재고 시나리오는 status='COMPLETED' 인 행 수를 세어 "재고보다 많이 팔렸나"를 확인한다.
-- 결제 시나리오는 결제할 주문(id=100)을 이 테이블에 만들고, 결제 후 status 를 PAID 로 바꾼다.
CREATE TABLE orders (
  id         BIGINT AUTO_INCREMENT PRIMARY KEY,
  product_id BIGINT      NOT NULL,
  status     VARCHAR(20) NOT NULL,
  -- 마이크로초까지 기록해 동시 주문의 순서를 볼 수 있게 한다
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
);

-- 결제 기록. 일부러 order_id에 유니크 제약을 두지 않는다 (P1·P2는 앱 코드로만 중복을 막는다)
-- 제약이 있으면 DB 가 중복을 막아 버려서, 앱 코드의 결함(확인 후 저장 경합)이 드러나지 않는다.
CREATE TABLE payments (
  id         BIGINT AUTO_INCREMENT PRIMARY KEY,
  order_id   BIGINT NOT NULL,
  amount     INT    NOT NULL,
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
);

-- P3 전용: 주문당 한 번만 들어갈 수 있는 결제 키 (DB가 중복을 막는다)
-- order_id 가 기본키라서 같은 주문 번호를 두 번 넣으면 DB 가 오류로 거부한다 (= 정상 구현의 예).
CREATE TABLE payment_keys (
  order_id BIGINT PRIMARY KEY
);

-- 재고 시나리오가 쓰는 상품 1번. 수량은 매 회차 setup 이 다시 1로 맞춘다.
INSERT INTO stock (product_id, qty) VALUES (1, 1);

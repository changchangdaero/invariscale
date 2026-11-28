CREATE TABLE stock (
  product_id BIGINT PRIMARY KEY,
  qty        INT NOT NULL
);

CREATE TABLE orders (
  id         BIGINT AUTO_INCREMENT PRIMARY KEY,
  product_id BIGINT      NOT NULL,
  status     VARCHAR(20) NOT NULL,
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
);

-- 결제 기록. 일부러 order_id에 유니크 제약을 두지 않는다 (P1·P2는 앱 코드로만 중복을 막는다)
CREATE TABLE payments (
  id         BIGINT AUTO_INCREMENT PRIMARY KEY,
  order_id   BIGINT NOT NULL,
  amount     INT    NOT NULL,
  created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
);

-- P3 전용: 주문당 한 번만 들어갈 수 있는 결제 키 (DB가 중복을 막는다)
CREATE TABLE payment_keys (
  order_id BIGINT PRIMARY KEY
);

INSERT INTO stock (product_id, qty) VALUES (1, 1);

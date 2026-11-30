| 시나리오 | 작성 시도 | 토큰(입/출) | 첫 불변식 | setup 이 지우는 표 | 대표 버전 판정 |
|---|---|---|---|---|---|
| stock_1 | 1 | 1084/1498 | `SELECT COUNT(*) <= 1 FROM orders WHERE product_id = 1 AND status = 'COMPLETED'` | orders, payment_keys, payments, stock | V2 local_lock ✓ · F1 pass ✓ |
| stock_2 | 1 | 1084/2211 | `SELECT COUNT(*) <= 1 FROM orders WHERE product_id = 1 AND status = 'COMPLETED'` | orders, payment_keys, payments, stock | V2 local_lock ✓ · F1 pass ✓ |
| stock_3 | 1 | 1084/1009 | `SELECT COUNT(*) <= 1 FROM orders WHERE product_id = 1 AND status = 'COMPLETED'` | orders, payment_keys, payments | V2 local_lock ✓ · F1 pass ✓ |
| stock_4 | 1 | 1084/1011 | `SELECT COUNT(*) <= 1 FROM orders WHERE product_id = 1 AND status = 'COMPLETED'` | orders, payment_keys, payments | V2 local_lock ✓ · F1 pass ✓ |
| stock_5 | 1 | 1084/1025 | `SELECT COUNT(*) <= 1 FROM orders WHERE product_id = 1 AND status = 'COMPLETED'` | orders, payment_keys, payments, stock | V2 local_lock ✓ · F1 pass ✓ |
| payment_1 | 1 | 1095/967 | `SELECT COUNT(*) <= 1 FROM payments WHERE order_id = 100` | orders, payment_keys, payments | P2 local_lock ✓ · P3 pass ✓ |
| payment_2 | 1 | 1095/947 | `SELECT COUNT(*) <= 1 FROM payments WHERE order_id = 100` | orders, payment_keys, payments | P2 local_lock ✓ · P3 pass ✓ |
| payment_3 | 1 | 1095/1044 | `SELECT COUNT(*) <= 1 FROM payments WHERE order_id = 100` | orders, payment_keys, payments, stock | P2 local_lock ✓ · P3 pass ✓ |
| payment_4 | 1 | 1095/1574 | `SELECT COUNT(*) <= 1 FROM payments WHERE order_id = 100` | orders, payment_keys, payments, stock | P2 local_lock ✓ · P3 pass ✓ |
| payment_5 | 1 | 1095/1560 | `SELECT COUNT(*) <= 1 FROM payments WHERE order_id = 100` | orders, payment_keys, payments, stock | P2 local_lock ✓ · P3 pass ✓ |

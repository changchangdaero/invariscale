package kr.ac.mju.invariscale.app;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface PaymentRepository extends JpaRepository<Payment, Long> {

    /** P1·P2: "이미 결제됐나?" 확인용 */
    boolean existsByOrderId(Long orderId);

    /** P3: 결제 키를 먼저 넣는다. 같은 주문이면 기본키 중복으로 DB가 거부한다 */
    @Modifying
    @Query(value = "INSERT INTO payment_keys (order_id) VALUES (:orderId)", nativeQuery = true)
    int insertKey(@Param("orderId") Long orderId);
}

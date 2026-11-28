package kr.ac.mju.invariscale.app;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/**
 * payments, payment_keys 테이블 접근.
 */
public interface PaymentRepository extends JpaRepository<Payment, Long> {

    /**
     * P1·P2: "이미 결제됐나?" 확인용.
     * Spring Data 가 메서드 이름을 보고 SELECT … FROM payments WHERE order_id = ? 를 만들어 준다.
     * 이 확인과 뒤이은 저장 사이의 틈이 확인 후 실행(check-then-act) 경합이 생기는 곳이다.
     */
    boolean existsByOrderId(Long orderId);

    /**
     * P3: 결제 키를 먼저 넣는다. 같은 주문이면 기본키 중복으로 DB가 거부한다.
     * 거부되면 DataIntegrityViolationException 이 나고, PaymentService 가 '이미 결제됨'으로 바꾼다.
     */
    @Modifying
    @Query(value = "INSERT INTO payment_keys (order_id) VALUES (:orderId)", nativeQuery = true)
    int insertKey(@Param("orderId") Long orderId);
}

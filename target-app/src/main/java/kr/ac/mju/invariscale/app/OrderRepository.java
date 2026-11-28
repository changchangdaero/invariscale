package kr.ac.mju.invariscale.app;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/**
 * orders 테이블 접근. 기본 저장(save)은 JpaRepository 가 제공한다.
 *
 * <p>재고 시나리오에서는 주문을 저장하고, 결제 시나리오에서는 결제된 주문의 상태를 PAID 로 바꾼다.
 */
public interface OrderRepository extends JpaRepository<PurchaseOrder, Long> {

    /**
     * 결제가 끝난 주문의 상태를 PAID 로 바꾼다 (P1~P3 공통).
     * 결제 시나리오의 두 번째 불변식 "결제가 있으면 주문은 PAID" 를 확인하는 대상이다.
     *
     * @return 바뀐 행 수
     */
    @Modifying
    @Query(value = "UPDATE orders SET status = 'PAID' WHERE id = :orderId", nativeQuery = true)
    int markPaid(@Param("orderId") Long orderId);
}

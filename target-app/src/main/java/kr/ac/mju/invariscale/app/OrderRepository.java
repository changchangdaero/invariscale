package kr.ac.mju.invariscale.app;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface OrderRepository extends JpaRepository<PurchaseOrder, Long> {

    @Modifying
    @Query(value = "UPDATE orders SET status = 'PAID' WHERE id = :orderId", nativeQuery = true)
    int markPaid(@Param("orderId") Long orderId);
}

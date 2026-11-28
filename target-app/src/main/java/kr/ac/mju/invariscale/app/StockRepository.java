package kr.ac.mju.invariscale.app;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface StockRepository extends JpaRepository<Stock, Long> {

    /** F1: 조건부 UPDATE. 재고가 있을 때만 DB가 한 문장으로 차감한다. 반환값 = 바뀐 행 수 */
    @Modifying
    @Query(value = "UPDATE stock SET qty = qty - 1 WHERE product_id = :productId AND qty > 0", nativeQuery = true)
    int decreaseIfAvailable(@Param("productId") Long productId);
}

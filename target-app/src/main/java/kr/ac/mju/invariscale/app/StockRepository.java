package kr.ac.mju.invariscale.app;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/**
 * stock 테이블 접근. findById / save 는 JpaRepository 가 제공한다 (V1~V4 가 사용).
 */
public interface StockRepository extends JpaRepository<Stock, Long> {

    /**
     * F1: 조건부 UPDATE. 재고가 있을 때만 DB가 한 문장으로 차감한다. 반환값 = 바뀐 행 수.
     *
     * <p>확인(qty > 0)과 차감(qty - 1)이 한 문장이라 사이에 틈이 없다.
     * 동시에 여러 요청이 와도 DB 가 행 잠금으로 줄을 세우므로 1만 성공하고 나머지는 0을 돌려받는다.
     */
    @Modifying
    @Query(value = "UPDATE stock SET qty = qty - 1 WHERE product_id = :productId AND qty > 0", nativeQuery = true)
    int decreaseIfAvailable(@Param("productId") Long productId);
}

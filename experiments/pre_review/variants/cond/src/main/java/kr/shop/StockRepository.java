package kr.shop;
import org.springframework.data.jpa.repository.*;
import org.springframework.data.repository.query.Param;
public interface StockRepository extends JpaRepository<Stock, Long> {
    @Modifying
    @Query(value = "UPDATE stock SET qty = qty - 1 WHERE product_id = :id AND qty > 0", nativeQuery = true)
    int decrease(@Param("id") Long id);
}

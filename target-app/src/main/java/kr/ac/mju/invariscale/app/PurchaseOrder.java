package kr.ac.mju.invariscale.app;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/**
 * 주문 한 건 (orders 테이블).
 *
 * <p>클래스 이름이 Order 가 아닌 이유: ORDER 는 SQL 예약어라 테이블·엔티티 이름으로 쓰면 헷갈리고 오류가 나기 쉽다.
 * 재고 시나리오의 불변식 "성공 주문 ≤ 초기 재고" 가 이 테이블에서 status='COMPLETED' 인 행을 센다.
 */
@Entity
@Table(name = "orders")
public class PurchaseOrder {
    /** 주문 번호. DB 가 자동으로 매긴다 */
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    /** 주문한 상품 번호 */
    @Column(name = "product_id")
    private Long productId;

    /** 주문 상태. 재고 시나리오는 COMPLETED, 결제 시나리오는 CREATED → PAID */
    private String status;

    /** JPA 가 DB 에서 읽어 올 때 쓰는 기본 생성자 */
    protected PurchaseOrder() {}

    public PurchaseOrder(Long productId, String status) {
        this.productId = productId;
        this.status = status;
    }

    public Long getId() { return id; }
}

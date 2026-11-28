package kr.ac.mju.invariscale.app;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/**
 * 상품별 재고 (stock 테이블). 실험에서는 매 회차 1번 상품의 재고를 1로 되돌린다 (시나리오의 setup).
 *
 * <p>V1~V4 는 이 엔티티를 읽어서(qty 확인) 자바에서 1 줄인 뒤 저장한다.
 * 이 "읽고-바꾸고-쓰기" 사이에 다른 요청이 끼어들면 갱신 손실이 생긴다 (OrderService 참고).
 */
@Entity
@Table(name = "stock")
public class Stock {
    /** 상품 번호 (기본키) */
    @Id
    @Column(name = "product_id")
    private Long productId;

    /** 남은 수량 */
    private int qty;

    /** JPA 가 DB 에서 읽어 올 때 쓰는 기본 생성자 */
    protected Stock() {}

    public Long getProductId() { return productId; }
    public int getQty() { return qty; }
    public void setQty(int qty) { this.qty = qty; }
}

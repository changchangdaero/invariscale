package kr.ac.mju.invariscale.app;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/**
 * 결제 기록 한 건 (payments 테이블).
 *
 * <p>일부러 order_id 에 유니크 제약을 두지 않았다 (db/init.sql).
 * 그래야 P1·P2 처럼 코드에서만 중복을 막는 버전의 결함이 실제로 드러난다.
 * 결제 시나리오의 불변식 "주문당 결제 기록 ≤ 1" 이 이 테이블을 센다.
 */
@Entity
@Table(name = "payments")
public class Payment {
    /** 결제 번호. DB 가 자동으로 매긴다 (AUTO_INCREMENT) */
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    /** 어느 주문의 결제인지 */
    @Column(name = "order_id")
    private Long orderId;

    /** 결제 금액. 중복 결제 시 청구 금액 합계를 보여 주는 데 쓴다 (시나리오의 observe) */
    private int amount;

    /** JPA 가 DB 에서 읽어 올 때 쓰는 기본 생성자 */
    protected Payment() {}

    public Payment(Long orderId, int amount) {
        this.orderId = orderId;
        this.amount = amount;
    }

    public Long getId() { return id; }
}

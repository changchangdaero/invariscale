package kr.ac.mju.invariscale.app;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

@Entity
@Table(name = "payments")
public class Payment {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "order_id")
    private Long orderId;

    private int amount;

    protected Payment() {}

    public Payment(Long orderId, int amount) {
        this.orderId = orderId;
        this.amount = amount;
    }

    public Long getId() { return id; }
}

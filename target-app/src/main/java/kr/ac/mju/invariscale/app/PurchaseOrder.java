package kr.ac.mju.invariscale.app;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

@Entity
@Table(name = "orders")
public class PurchaseOrder {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "product_id")
    private Long productId;

    private String status;

    protected PurchaseOrder() {}

    public PurchaseOrder(Long productId, String status) {
        this.productId = productId;
        this.status = status;
    }

    public Long getId() { return id; }
}

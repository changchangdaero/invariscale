package kr.shop;
import jakarta.persistence.*;
@Entity
@Table(name = "orders")
public class PurchaseOrder {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @Column(name = "product_id")
    private Long productId;
    private String status;
    @Column(name = "order_no")
    private Long orderNo;
    public void setOrderNo(Long n) { this.orderNo = n; }
    protected PurchaseOrder() {}
    public PurchaseOrder(Long productId, String status) { this.productId = productId; this.status = status; }
    public Long getId() { return id; }
}

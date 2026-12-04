package kr.shop;
import jakarta.persistence.*;
@Entity
@Table(name = "stock")
public class Stock {
    @Id
    @Column(name = "product_id")
    private Long productId;
    private int qty;
    protected Stock() {}
    public Long getProductId() { return productId; }
    public int getQty() { return qty; }
    public void setQty(int qty) { this.qty = qty; }
}

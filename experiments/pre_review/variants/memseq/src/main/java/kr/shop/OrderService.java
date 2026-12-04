package kr.shop;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;
import java.util.concurrent.atomic.AtomicLong;
@Service
public class OrderService {
    private final StockRepository stockRepository;
    private final OrderRepository orderRepository;
    private final TransactionTemplate tx;
    private final AtomicLong seq = new AtomicLong();
    public OrderService(StockRepository stockRepository, OrderRepository orderRepository, TransactionTemplate tx) {
        this.stockRepository = stockRepository;
        this.orderRepository = orderRepository;
        this.tx = tx;
    }
    @Transactional
    public Long place(long productId) {
        if (stockRepository.decrease(productId) == 0) { return null; }
        PurchaseOrder o = new PurchaseOrder(productId, "COMPLETED");
        o.setOrderNo(seq.incrementAndGet());
        return orderRepository.save(o).getId();
    }
}

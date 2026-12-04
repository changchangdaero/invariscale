package kr.shop;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;

@Service
public class OrderService {
    private final StockRepository stockRepository;
    private final OrderRepository orderRepository;
    private final TransactionTemplate tx;

    public OrderService(StockRepository stockRepository, OrderRepository orderRepository, TransactionTemplate tx) {
        this.stockRepository = stockRepository;
        this.orderRepository = orderRepository;
        this.tx = tx;
    }
    @Transactional
    public synchronized Long place(long productId) {
        if (stockRepository.decrease(productId) == 0) { return null; }
        return orderRepository.save(new PurchaseOrder(productId, "COMPLETED")).getId();
    }
}

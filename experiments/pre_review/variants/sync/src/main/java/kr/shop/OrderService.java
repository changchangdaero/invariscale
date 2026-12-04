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
    public Long place(long productId) {
        synchronized (this) { return tx.execute(s -> work(productId)); }
    }
    private Long work(long productId) {
        Stock stock = stockRepository.findById(productId).orElseThrow();
        if (stock.getQty() < 1) {
            return null;
        }
        stock.setQty(stock.getQty() - 1);
        stockRepository.save(stock);
        return orderRepository.save(new PurchaseOrder(productId, "COMPLETED")).getId();
    }
}

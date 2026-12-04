package kr.shop;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
@Service
public class OrderService {
    private final StockRepository stockRepository;
    private final OrderRepository orderRepository;
    public OrderService(StockRepository stockRepository, OrderRepository orderRepository) {
        this.stockRepository = stockRepository;
        this.orderRepository = orderRepository;
    }
    @Transactional
    public Long place(long productId) {
        Stock stock = stockRepository.findById(productId).orElseThrow();
        if (stock.getQty() < 1) {
            return null;
        }
        stock.setQty(stock.getQty() - 1);
        stockRepository.save(stock);
        return orderRepository.save(new PurchaseOrder(productId, "COMPLETED")).getId();
    }
}

package kr.ac.mju.invariscale.app;

import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * CI 시연용 "실제 서비스 코드" 역할의 주문 처리 (POST /shop/orders).
 *
 * <p>OrderService 는 실험을 위해 결함 버전을 환경 변수로 고르지만, 이 클래스는 버전이 하나뿐이다.
 * 개발자가 이 코드를 고쳐 PR 을 올리면, GitHub Actions(.github/workflows/invariscale.yml)가
 * InvariScale 로 서버 1대·3대 검사를 돌려 결함이 있으면 PR 을 실패로 표시한다.
 *
 * <p>main 의 구현은 정상(조건부 UPDATE)이다. 시연용 PR 은 이 메서드만 바꾼다.
 * <ul>
 *   <li>데모 PR 1: {@code @Transactional} 메서드에 {@code synchronized} — 흔한 실수.
 *       잠금은 메서드가 끝날 때 풀리지만 커밋은 그 뒤(프록시)에서 일어난다 → 서버 1대에서도 깨진다</li>
 *   <li>데모 PR 2: 트랜잭션 전체를 {@code synchronized} 로 감쌈 — 서버 1대 테스트(JUnit)는 통과하지만
 *       서버 3대에서 깨진다</li>
 * </ul>
 */
@Service
public class ShopOrderService {

    private final StockRepository stockRepository;
    private final OrderRepository orderRepository;
    private final TransactionTemplate tx;

    public ShopOrderService(StockRepository stockRepository, OrderRepository orderRepository,
                            TransactionTemplate tx) {
        this.stockRepository = stockRepository;
        this.orderRepository = orderRepository;
        this.tx = tx;
    }

    /**
     * 상품 하나를 주문한다.
     *
     * <p>동시에 주문이 들어와도 재고가 꼬이지 않도록, 트랜잭션 전체(커밋까지)를 synchronized 안에서 처리한다.
     * (@Transactional + synchronized 는 커밋 전에 잠금이 풀리는 문제가 있어서 TransactionTemplate 으로 감쌌다)
     */
    public synchronized OrderResult place(long productId) {
        return tx.execute(status -> {
            Stock stock = stockRepository.findById(productId).orElseThrow();
            if (stock.getQty() < 1) {
                return OrderResult.outOfStock();
            }
            stock.setQty(stock.getQty() - 1);
            PurchaseOrder order = orderRepository.save(new PurchaseOrder(productId, "COMPLETED"));
            return OrderResult.success(order.getId());
        });
    }
}

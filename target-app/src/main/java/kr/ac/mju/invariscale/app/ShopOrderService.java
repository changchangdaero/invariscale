package kr.ac.mju.invariscale.app;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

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

    public ShopOrderService(StockRepository stockRepository, OrderRepository orderRepository) {
        this.stockRepository = stockRepository;
        this.orderRepository = orderRepository;
    }

    /**
     * 상품 하나를 주문한다.
     *
     * <p>재고 확인과 차감을 DB 한 문장(UPDATE … WHERE qty > 0)으로 한다.
     * DB 가 행 잠금으로 한 번에 하나만 성공시키므로 서버가 몇 대든 재고보다 많이 팔리지 않는다.
     *
     * @param productId 주문할 상품 번호
     * @return 성공이면 주문 번호, 품절이면 실패
     */
    @Transactional
    public OrderResult place(long productId) {
        if (stockRepository.decreaseIfAvailable(productId) == 0) {
            return OrderResult.outOfStock();
        }
        PurchaseOrder order = orderRepository.save(new PurchaseOrder(productId, "COMPLETED"));
        return OrderResult.success(order.getId());
    }
}

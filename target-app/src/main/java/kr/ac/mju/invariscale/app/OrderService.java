package kr.ac.mju.invariscale.app;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * 같은 주문 로직을 잠금 방식만 바꿔 실행한다. 모드는 환경 변수 LOCK_MODE로 고른다.
 *
 *   none       V1  잠금 없음: 조회 → 수정 → 저장
 *   sync       V2  synchronized(this): 커밋까지 잠금 안에서 끝남 (서버 안 잠금)
 *   static     V3  synchronized(클래스): static이어도 JVM 하나를 넘지 못함
 *   sync_in_tx V4  트랜잭션 안의 synchronized: 잠금이 풀린 뒤에 커밋됨 (커밋 시점 오류)
 *   cond       F1  조건부 UPDATE: DB가 한 문장으로 차감 (정상)
 */
@Service
public class OrderService {

    private final StockRepository stockRepository;
    private final OrderRepository orderRepository;
    private final TransactionTemplate tx;
    private final String lockMode;

    public OrderService(StockRepository stockRepository, OrderRepository orderRepository,
                        TransactionTemplate tx, @Value("${app.lock-mode}") String lockMode) {
        this.stockRepository = stockRepository;
        this.orderRepository = orderRepository;
        this.tx = tx;
        this.lockMode = lockMode;
    }

    public String lockMode() { return lockMode; }

    public OrderResult place(long productId) {
        return switch (lockMode) {
            case "none" -> tx.execute(s -> readModifyWrite(productId));
            case "sync" -> {
                synchronized (this) {
                    long enter = Clock.micros();
                    OrderResult r = tx.execute(s -> readModifyWrite(productId)); // 커밋까지 잠금 안
                    yield r.withLock(enter, Clock.micros());
                }
            }
            case "static" -> {
                synchronized (OrderService.class) {
                    long enter = Clock.micros();
                    OrderResult r = tx.execute(s -> readModifyWrite(productId));
                    yield r.withLock(enter, Clock.micros());
                }
            }
            case "sync_in_tx" -> tx.execute(s -> {
                synchronized (this) {
                    long enter = Clock.micros();
                    OrderResult r = readModifyWrite(productId);
                    return r.withLock(enter, Clock.micros());
                } // 잠금은 여기서 풀리고, 커밋은 tx.execute가 끝날 때 일어난다
            });
            case "cond" -> tx.execute(s -> conditionalUpdate(productId));
            default -> throw new IllegalStateException("unknown LOCK_MODE: " + lockMode);
        };
    }

    /** 흔한 JPA 패턴: 읽고, 값을 바꾸고, 저장한다 */
    private OrderResult readModifyWrite(long productId) {
        Stock stock = stockRepository.findById(productId).orElseThrow();
        if (stock.getQty() < 1) {
            return OrderResult.outOfStock();
        }
        stock.setQty(stock.getQty() - 1);
        stockRepository.save(stock);
        PurchaseOrder order = orderRepository.save(new PurchaseOrder(productId, "COMPLETED"));
        return OrderResult.success(order.getId());
    }

    /** 정상 구현: 재고 확인과 차감을 DB 한 문장으로 */
    private OrderResult conditionalUpdate(long productId) {
        if (stockRepository.decreaseIfAvailable(productId) == 0) {
            return OrderResult.outOfStock();
        }
        PurchaseOrder order = orderRepository.save(new PurchaseOrder(productId, "COMPLETED"));
        return OrderResult.success(order.getId());
    }
}

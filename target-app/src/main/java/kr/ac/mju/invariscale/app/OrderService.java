package kr.ac.mju.invariscale.app;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * 주문 처리(재고 1개 차감 + 주문 저장). 같은 주문 로직을 잠금 방식만 바꿔 실행한다.
 *
 * <p>InvariScale 실험에서 "결함을 일부러 심어 둔 문제지" 역할을 한다.
 * 버전마다 결함이 어느 조건(C1 순차·1대 / C2 동시·1대 / C3 동시·3대)에서 드러나는지 미리 알고 있으므로,
 * 도구의 판정이 맞았는지 채점할 수 있다. 버전은 환경 변수 LOCK_MODE 로 고른다 (application.yml 의 app.lock-mode).
 *
 * <pre>
 *   LOCK_MODE   버전  코드 모양                         왜 결함인가 / 왜 정상인가                     예상 판정
 *   ─────────   ────  ───────────────────────────────   ─────────────────────────────────────────   ──────────
 *   none        V1    읽기 → 값 바꾸기 → 저장            동시에 들어온 요청들이 같은 재고(1)를 읽고      C2부터 위반
 *                     (잠금 없음)                        각자 0으로 덮어쓴다 → 여러 건 판매             (막는 장치 없음)
 *   sync        V2    synchronized(this) 로 감쌈          서버 1대에선 한 번에 하나씩이라 정상.          C3에서만 위반
 *                     (커밋까지 잠금 안)                  서버 3대면 서버마다 잠금이 따로 있어            (서버 안 잠금)
 *                                                        3건까지 팔린다
 *   static      V3    synchronized(OrderService.class)   static 이어도 잠금은 JVM(프로세스) 하나 안에서만  C3에서만 위반
 *                                                        통한다. V2 와 같은 결함                         (서버 안 잠금)
 *   sync_in_tx  V4    트랜잭션 안에서 synchronized        잠금이 풀린 '뒤에' 커밋된다. 다음 요청이 잠금에    C2부터 위반
 *                                                        들어와 커밋 전의 옛 재고(1)를 읽는다             (커밋 전 풀림)
 *   cond        F1    UPDATE … WHERE qty > 0              확인과 차감을 DB 한 문장으로 한다.             미재현 (정상)
 *                     (조건부 UPDATE)                     DB 가 행 잠금으로 한 번에 하나만 성공시킨다
 *   nocheck     L1    재고를 확인하지 않고 차감            한 명씩 보내도 재고가 음수가 되도록 판다.       C1부터 위반
 *                     (재고 확인 누락)                    동시성과 무관한 로직 결함 — invariscale new 의    (로직 오류)
 *                                                        점검 3 이 '규칙이 빡빡한지 앱이 틀렸는지' 가를 수
 *                                                        없는 상황을 재현하는 용도 (Shopizer '담아 두고 결제'와 같은 모양)
 * </pre>
 *
 * <p>잠금이 있는 버전은 잠금에 들어간 시각/나온 시각을 OrderResult 에 담아 응답 헤더로 돌려준다.
 * InvariScale 은 이 기록으로 V1(잠금 기록 없음)과 V4(잠금은 차례로 지났는데 여러 건 성공)를 구분한다.
 */
@Service
public class OrderService {

    private final StockRepository stockRepository;
    private final OrderRepository orderRepository;
    /** 트랜잭션 범위를 코드로 직접 정하려고 @Transactional 대신 TransactionTemplate 을 쓴다.
     *  그래야 "잠금 안에 트랜잭션"(V2)과 "트랜잭션 안에 잠금"(V4)을 정확히 나눠 만들 수 있다. */
    private final TransactionTemplate tx;
    private final String lockMode;

    public OrderService(StockRepository stockRepository, OrderRepository orderRepository,
                        TransactionTemplate tx, @Value("${app.lock-mode}") String lockMode) {
        this.stockRepository = stockRepository;
        this.orderRepository = orderRepository;
        this.tx = tx;
        this.lockMode = lockMode;
    }

    /** 지금 어떤 버전으로 떠 있는지 (응답 헤더 X-Lock-Mode, /health 에 표시) */
    public String lockMode() { return lockMode; }

    /**
     * 상품 하나를 주문한다. LOCK_MODE 에 따라 잠금 방식만 다르고, 안쪽 로직은 같다.
     *
     * @param productId 주문할 상품 번호
     * @return 성공 여부, 주문 번호, (잠금이 있는 버전이면) 잠금 구간
     */
    public OrderResult place(long productId) {
        return switch (lockMode) {
            // V1: 잠금 없음. 트랜잭션 하나 안에서 읽고-바꾸고-쓴다.
            case "none" -> tx.execute(s -> readModifyWrite(productId));

            // V2: 잠금 → 트랜잭션 시작 → … → 커밋 → 잠금 해제.
            // 커밋이 잠금 안에서 끝나므로 서버 1대에서는 정상이다. 문제는 서버가 여러 대일 때다.
            case "sync" -> {
                synchronized (this) {
                    long enter = Clock.micros();
                    OrderResult r = tx.execute(s -> readModifyWrite(productId)); // 커밋까지 잠금 안
                    yield r.withLock(enter, Clock.micros());
                }
            }

            // V3: 잠금 대상을 클래스로 바꿔도 JVM 하나를 넘지 못한다 (서버마다 클래스가 따로 로딩된다).
            case "static" -> {
                synchronized (OrderService.class) {
                    long enter = Clock.micros();
                    OrderResult r = tx.execute(s -> readModifyWrite(productId));
                    yield r.withLock(enter, Clock.micros());
                }
            }

            // V4: 트랜잭션 시작 → 잠금 → … → 잠금 해제 → 커밋.
            // 잠금이 풀린 순간과 커밋 사이에 틈이 있다. 그 틈에 다음 요청이 잠금에 들어와
            // 아직 커밋되지 않은(=DB 에서는 여전히 1인) 재고를 읽는다.
            case "sync_in_tx" -> tx.execute(s -> {
                synchronized (this) {
                    long enter = Clock.micros();
                    OrderResult r = readModifyWrite(productId);
                    return r.withLock(enter, Clock.micros());
                } // 잠금은 여기서 풀리고, 커밋은 tx.execute가 끝날 때 일어난다
            });

            // F1: 정상 구현. 잠금 대신 DB 의 조건부 UPDATE 로 확인과 차감을 한 번에 한다.
            case "cond" -> tx.execute(s -> conditionalUpdate(productId));

            // L1: 재고 확인 누락 (로직 결함). 잠금과 무관하게 한 명씩 보내도 깨진다
            case "nocheck" -> tx.execute(s -> noStockCheck(productId));

            default -> throw new IllegalStateException("unknown LOCK_MODE: " + lockMode);
        };
    }

    /**
     * 흔한 JPA 패턴: 읽고, 값을 바꾸고, 저장한다 (V1~V4 공통).
     *
     * <p>findById 로 읽은 값(qty)을 자바에서 확인하고 1 줄여 저장한다.
     * 두 요청이 같은 qty=1 을 읽으면 둘 다 "재고 있음"으로 통과하고, 둘 다 qty=0 을 쓴다 (갱신 손실).
     * 그래서 재고는 0 에서 멈추고 음수가 되지 않지만, 주문은 여러 건 저장된다.
     */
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

    /**
     * 로직 결함(L1): 재고가 있는지 보지 않고 차감한다. 한 명씩 와도 재고가 음수가 되고 주문이 계속 저장된다.
     */
    private OrderResult noStockCheck(long productId) {
        Stock stock = stockRepository.findById(productId).orElseThrow();
        stock.setQty(stock.getQty() - 1);
        stockRepository.save(stock);
        PurchaseOrder order = orderRepository.save(new PurchaseOrder(productId, "COMPLETED"));
        return OrderResult.success(order.getId());
    }

    /**
     * 정상 구현(F1): 재고 확인과 차감을 DB 한 문장으로 한다.
     *
     * <p>UPDATE stock SET qty = qty - 1 WHERE product_id = ? AND qty > 0
     * DB 가 그 행을 잠그고 조건을 확인하므로, 동시에 와도 한 요청만 1행을 바꾼다.
     * 바뀐 행이 0개면 품절이다. 서버가 몇 대든 DB 는 하나라서 결과가 같다.
     */
    private OrderResult conditionalUpdate(long productId) {
        if (stockRepository.decreaseIfAvailable(productId) == 0) {
            return OrderResult.outOfStock();
        }
        PurchaseOrder order = orderRepository.save(new PurchaseOrder(productId, "COMPLETED"));
        return OrderResult.success(order.getId());
    }
}

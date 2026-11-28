package kr.ac.mju.invariscale.app;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * 같은 결제 로직을 중복 방지 방식만 바꿔 실행한다. 모드는 환경 변수 PAY_MODE로 고른다.
 *
 *   none    P1  확인 후 저장: "결제가 있나?" 조회 → 없으면 저장
 *   sync    P2  P1을 synchronized(this)로 감쌈 (커밋까지 잠금 안) — 서버 안 잠금
 *   unique  P3  결제 키(order_id 기본키)를 먼저 넣어 DB가 중복을 거부 (정상)
 */
@Service
public class PaymentService {

    private final PaymentRepository paymentRepository;
    private final OrderRepository orderRepository;
    private final TransactionTemplate tx;
    private final String payMode;

    public PaymentService(PaymentRepository paymentRepository, OrderRepository orderRepository,
                          TransactionTemplate tx, @Value("${app.pay-mode}") String payMode) {
        this.paymentRepository = paymentRepository;
        this.orderRepository = orderRepository;
        this.tx = tx;
        this.payMode = payMode;
    }

    public String payMode() { return payMode; }

    public OrderResult pay(long orderId, int amount) {
        return switch (payMode) {
            case "none" -> tx.execute(s -> checkThenSave(orderId, amount));
            case "sync" -> {
                synchronized (this) {
                    long enter = Clock.micros();
                    OrderResult r = tx.execute(s -> checkThenSave(orderId, amount)); // 커밋까지 잠금 안
                    yield r.withLock(enter, Clock.micros());
                }
            }
            case "unique" -> {
                try {
                    yield tx.execute(s -> keyThenSave(orderId, amount));
                } catch (DataIntegrityViolationException duplicate) {
                    yield OrderResult.outOfStock(); // 이미 결제된 주문
                }
            }
            default -> throw new IllegalStateException("unknown PAY_MODE: " + payMode);
        };
    }

    /** 흔한 패턴: 이미 결제됐는지 확인하고, 없으면 저장한다 */
    private OrderResult checkThenSave(long orderId, int amount) {
        if (paymentRepository.existsByOrderId(orderId)) {
            return OrderResult.outOfStock();
        }
        Payment payment = paymentRepository.save(new Payment(orderId, amount));
        orderRepository.markPaid(orderId);
        return OrderResult.success(payment.getId());
    }

    /** 정상 구현: DB가 기본키로 중복을 거부한다. 동시에 들어온 두 번째 요청은 첫 번째 커밋을 기다린 뒤 실패한다 */
    private OrderResult keyThenSave(long orderId, int amount) {
        paymentRepository.insertKey(orderId);
        Payment payment = paymentRepository.save(new Payment(orderId, amount));
        orderRepository.markPaid(orderId);
        return OrderResult.success(payment.getId());
    }
}

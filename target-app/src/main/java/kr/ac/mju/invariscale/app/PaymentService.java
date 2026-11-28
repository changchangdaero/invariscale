package kr.ac.mju.invariscale.app;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * 결제 처리(결제 기록 저장 + 주문 상태를 PAID 로). 같은 결제 로직을 중복 방지 방식만 바꿔 실행한다.
 *
 * <p>재고(OrderService)와 다른 두 번째 업무 규칙 "주문 하나에 결제는 한 번만"으로,
 * 같은 도구가 다른 규칙에서도 같은 판정을 내리는지 확인하는 데 쓴다.
 * 결제 버튼을 연타하거나 클라이언트가 자동 재시도하는 상황을 흉내 낸다.
 * 버전은 환경 변수 PAY_MODE 로 고른다 (application.yml 의 app.pay-mode).
 *
 * <pre>
 *   PAY_MODE  버전  코드 모양                         왜 결함인가 / 왜 정상인가                     예상 판정
 *   ────────  ────  ───────────────────────────────   ─────────────────────────────────────────   ──────────
 *   none      P1    "결제 있나?" 조회 → 없으면 저장     동시에 온 요청들이 모두 "없음"을 보고           C2부터 위반
 *                   (확인 후 실행)                     각자 저장한다 → 결제 여러 건                    (막는 장치 없음)
 *   sync      P2    P1 을 synchronized(this)로 감쌈    서버 1대에선 정상. 서버 3대면 서버마다          C3에서만 위반
 *                   (커밋까지 잠금 안)                  한 번씩 → 결제 3건                              (서버 안 잠금)
 *   unique    P3    결제 키(order_id 가 기본키)를       같은 주문의 두 번째 키 저장을 DB 가 거부한다.    미재현 (정상)
 *                   먼저 저장 → 결제 저장               서버 수와 무관하다
 * </pre>
 *
 * <p>성공/거절 결과는 재고와 같은 OrderResult 로 돌려준다. outOfStock() 은 여기서 "이미 결제됨"을 뜻한다.
 */
@Service
public class PaymentService {

    private final PaymentRepository paymentRepository;
    private final OrderRepository orderRepository;
    /** OrderService 와 같은 이유로, 트랜잭션 범위를 코드로 직접 정한다 */
    private final TransactionTemplate tx;
    private final String payMode;

    public PaymentService(PaymentRepository paymentRepository, OrderRepository orderRepository,
                          TransactionTemplate tx, @Value("${app.pay-mode}") String payMode) {
        this.paymentRepository = paymentRepository;
        this.orderRepository = orderRepository;
        this.tx = tx;
        this.payMode = payMode;
    }

    /** 지금 어떤 버전으로 떠 있는지 (응답 헤더 X-Lock-Mode, /health 에 표시) */
    public String payMode() { return payMode; }

    /**
     * 주문 하나를 결제한다. PAY_MODE 에 따라 중복 방지 방식만 다르다.
     *
     * @param orderId 결제할 주문 번호
     * @param amount  결제 금액 (중복 결제 피해를 금액으로 보여 주기 위해 기록)
     * @return 성공이면 결제 번호, 이미 결제된 주문이면 실패
     */
    public OrderResult pay(long orderId, int amount) {
        return switch (payMode) {
            // P1: 아무 장치 없이 확인 후 저장
            case "none" -> tx.execute(s -> checkThenSave(orderId, amount));

            // P2: 잠금 안에서 트랜잭션을 끝낸다 (재고의 V2 와 같은 모양)
            case "sync" -> {
                synchronized (this) {
                    long enter = Clock.micros();
                    OrderResult r = tx.execute(s -> checkThenSave(orderId, amount)); // 커밋까지 잠금 안
                    yield r.withLock(enter, Clock.micros());
                }
            }

            // P3: DB 제약으로 막는다. 두 번째 요청은 기본키 중복 예외가 나므로 '이미 결제됨'으로 바꾼다.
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

    /**
     * 흔한 패턴: 이미 결제됐는지 확인하고, 없으면 저장한다 (P1, P2 공통).
     *
     * <p>확인(SELECT)과 저장(INSERT) 사이에 틈이 있다. 그 틈에 다른 요청도 확인을 하면
     * 둘 다 "결제 없음"을 보고 둘 다 저장한다. payments.order_id 에 유니크 제약이 없어서
     * DB 도 막지 않는다 (db/init.sql 에서 일부러 뺐다).
     */
    private OrderResult checkThenSave(long orderId, int amount) {
        if (paymentRepository.existsByOrderId(orderId)) {
            return OrderResult.outOfStock();
        }
        Payment payment = paymentRepository.save(new Payment(orderId, amount));
        orderRepository.markPaid(orderId);
        return OrderResult.success(payment.getId());
    }

    /**
     * 정상 구현(P3): DB 가 기본키로 중복을 거부한다.
     *
     * <p>payment_keys 테이블의 기본키가 order_id 다. 같은 주문 번호를 두 번째로 넣으려는 요청은
     * 첫 요청이 커밋할 때까지 기다렸다가 중복 키 오류로 실패한다. 서버 수와 상관없이 DB 하나가 막는다.
     */
    private OrderResult keyThenSave(long orderId, int amount) {
        paymentRepository.insertKey(orderId);
        Payment payment = paymentRepository.save(new Payment(orderId, amount));
        orderRepository.markPaid(orderId);
        return OrderResult.success(payment.getId());
    }
}

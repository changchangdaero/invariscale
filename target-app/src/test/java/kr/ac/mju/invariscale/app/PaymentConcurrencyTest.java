package kr.ac.mju.invariscale.app;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.RepeatedTest;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;

/**
 * 실험 5 — 기존 방법 비교: 결제 버전. OrderConcurrencyTest 와 같은 모양의 JUnit 동시성 테스트다.
 *
 * <p>같은 주문으로 결제 요청 10개를 동시에 보내고, 결제 기록이 1건 이하인지 assert 한다.
 * P2(synchronized)는 JVM 하나 안에서는 막히므로 이 테스트를 통과하지만, 서버 여러 대에서는 3번 결제된다.
 *
 * <p>실행: experiments/exp5_baselines.sh 가 PAY_MODE 를 바꿔 가며 돌린다 (30번 반복).
 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.NONE)
class PaymentConcurrencyTest {

    private static final int THREADS = 10;
    private static final long ORDER_ID = 100L;

    @Autowired
    PaymentService paymentService;

    @Autowired
    JdbcTemplate jdbc;

    @RepeatedTest(30)
    @DisplayName("같은 주문에 결제 요청 10개가 동시에 와도 1번만 결제된다")
    void concurrentPaymentsDoNotDuplicate() throws Exception {
        // 준비: 결제 안 된 주문 100번 (InvariScale 결제 시나리오의 setup 과 같은 상태)
        jdbc.update("DELETE FROM payments WHERE order_id = ?", ORDER_ID);
        jdbc.update("DELETE FROM payment_keys WHERE order_id = ?", ORDER_ID);
        jdbc.update("DELETE FROM orders WHERE id = ?", ORDER_ID);
        jdbc.update("INSERT INTO orders (id, product_id, status) VALUES (?, 2, 'CREATED')", ORDER_ID);

        ExecutorService pool = Executors.newFixedThreadPool(THREADS);
        CountDownLatch ready = new CountDownLatch(THREADS);
        CountDownLatch start = new CountDownLatch(1);
        CountDownLatch done = new CountDownLatch(THREADS);

        for (int i = 0; i < THREADS; i++) {
            pool.submit(() -> {
                ready.countDown();
                try {
                    start.await();
                    paymentService.pay(ORDER_ID, 10000);
                } catch (Exception ignored) {
                    // 결제 하나가 예외로 끝나도 나머지 결과로 판단한다
                } finally {
                    done.countDown();
                }
            });
        }
        ready.await();
        start.countDown();
        done.await(30, TimeUnit.SECONDS);
        pool.shutdown();

        Integer payments = jdbc.queryForObject(
                "SELECT COUNT(*) FROM payments WHERE order_id = ?", Integer.class, ORDER_ID);
        assertThat(payments).as("결제 기록 수 (주문 1건)").isLessThanOrEqualTo(1);
    }
}

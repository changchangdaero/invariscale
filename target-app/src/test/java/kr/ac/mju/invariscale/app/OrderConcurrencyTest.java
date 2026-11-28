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
 * 실험 5 — 기존 방법 비교: "현업 개발자가 쓰는 JUnit 동시성 테스트"를 그대로 재현한 것.
 *
 * <p>블로그·강의에서 동시성 문제를 확인할 때 가장 흔히 쓰는 모양이다.
 * 스레드 10개가 출발 신호(CountDownLatch)를 기다렸다가 동시에 주문하고,
 * 끝난 뒤 DB 를 조회해 "재고보다 많이 팔리지 않았나"를 assert 한다.
 *
 * <p>이 테스트가 보여 주려는 한계
 * <ul>
 *   <li>테스트는 JVM(=서버) 하나 안에서 돈다. 그래서 InvariScale 의 C2(동시·1대)와 같은 상황만 만든다.</li>
 *   <li>V2·V3(synchronized)처럼 서버 안에서만 막는 잠금은 이 테스트를 <b>통과</b>한다.
 *       운영(서버 여러 대)에서는 뚫리는데도.</li>
 *   <li>실패하더라도 "expected ≤ 1 but was 10" 만 나온다. 왜 깨졌는지(장치 없음? 커밋 전 풀림?)는 알려 주지 않는다.</li>
 * </ul>
 *
 * <p>실행: experiments/exp5_baselines.sh 가 LOCK_MODE 를 바꿔 가며 돌린다.
 * 30번 반복(@RepeatedTest)해서 InvariScale 의 조건당 30회와 같은 횟수로 비교한다.
 * DB 는 docker compose 의 MySQL 을 쓴다 (DB_URL 환경 변수).
 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.NONE)
class OrderConcurrencyTest {

    /** 동시에 주문할 사람 수. InvariScale 시나리오의 concurrency 와 같게 */
    private static final int THREADS = 10;

    @Autowired
    OrderService orderService;

    @Autowired
    JdbcTemplate jdbc;

    @RepeatedTest(30)
    @DisplayName("재고 1개에 10명이 동시에 주문해도 1개만 팔린다")
    void concurrentOrdersDoNotOversell() throws Exception {
        // 준비: 재고 1개, 주문 없음 (InvariScale 시나리오의 setup 과 같은 상태)
        jdbc.update("DELETE FROM orders WHERE product_id = 1");
        jdbc.update("UPDATE stock SET qty = 1 WHERE product_id = 1");

        ExecutorService pool = Executors.newFixedThreadPool(THREADS);
        CountDownLatch ready = new CountDownLatch(THREADS);   // 모든 스레드가 준비됐는지
        CountDownLatch start = new CountDownLatch(1);         // 동시 출발 신호
        CountDownLatch done = new CountDownLatch(THREADS);    // 모두 끝났는지

        for (int i = 0; i < THREADS; i++) {
            pool.submit(() -> {
                ready.countDown();
                try {
                    start.await();
                    orderService.place(1L);
                } catch (Exception ignored) {
                    // 주문 하나가 예외로 끝나도 나머지 결과로 판단한다
                } finally {
                    done.countDown();
                }
            });
        }
        ready.await();
        start.countDown();                 // 10개 스레드 동시 출발
        done.await(30, TimeUnit.SECONDS);
        pool.shutdown();

        // 검증: 응답이 아니라 DB 에 남은 성공 주문 수로 본다 (InvariScale 의 불변식과 같은 규칙)
        Integer sold = jdbc.queryForObject(
                "SELECT COUNT(*) FROM orders WHERE product_id = 1 AND status = 'COMPLETED'", Integer.class);
        assertThat(sold).as("성공 주문 수 (재고 1)").isLessThanOrEqualTo(1);
    }
}

package kr.ac.mju.invariscale.app;

import java.time.Instant;

/**
 * 증거 헤더에 넣을 현재 시각 (epoch 마이크로초).
 *
 * <p>왜 System.nanoTime() 이 아닌가: nanoTime 은 JVM 마다 기준점이 달라서
 * 서버(컨테이너) 사이에 비교할 수 없다. epoch 기준 시각은 같은 호스트의 컨테이너끼리 같은 시계를 쓰므로
 * "app-1 이 잠금에 들어간 시각 vs app-3 이 잠금에 들어간 시각"을 비교할 수 있다.
 * InvariScale 실행기(sender.py)와 MySQL 쿼리 기록(sqllog.py)도 같은 epoch 마이크로초 기준으로 맞춘다.
 *
 * <p>밀리초가 아닌 마이크로초인 이유: 동시 요청들은 1ms 안에 몰려 들어오므로 밀리초로는 순서가 안 보인다.
 */
final class Clock {
    private Clock() {}

    /** 지금 시각을 epoch 마이크로초로 */
    static long micros() {
        Instant now = Instant.now();
        return now.getEpochSecond() * 1_000_000L + now.getNano() / 1_000;
    }
}

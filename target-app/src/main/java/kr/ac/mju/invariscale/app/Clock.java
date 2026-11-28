package kr.ac.mju.invariscale.app;

import java.time.Instant;

/** 같은 호스트의 컨테이너끼리 비교할 수 있도록 epoch 마이크로초를 쓴다 */
final class Clock {
    private Clock() {}

    static long micros() {
        Instant now = Instant.now();
        return now.getEpochSecond() * 1_000_000L + now.getNano() / 1_000;
    }
}

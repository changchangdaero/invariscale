package kr.ac.mju.invariscale.app;

/** lockEnter/lockExit은 잠금 구간이 있는 모드에서만 채워진다 (0이면 없음) */
public record OrderResult(boolean success, Long orderId, long lockEnter, long lockExit) {

    static OrderResult success(Long orderId) { return new OrderResult(true, orderId, 0, 0); }

    static OrderResult outOfStock() { return new OrderResult(false, null, 0, 0); }

    OrderResult withLock(long enter, long exit) { return new OrderResult(success, orderId, enter, exit); }
}

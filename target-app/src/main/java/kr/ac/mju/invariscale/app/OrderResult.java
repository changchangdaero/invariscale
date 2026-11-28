package kr.ac.mju.invariscale.app;

/**
 * 주문·결제 처리 결과. 컨트롤러가 이 값으로 응답 코드와 증거 헤더를 만든다.
 *
 * @param success   성공했는지 (주문 성공 / 결제 성공)
 * @param orderId   성공 시 새로 만든 번호 (주문 번호 또는 결제 번호), 실패면 null
 * @param lockEnter 잠금에 들어간 시각 (epoch 마이크로초). 잠금이 없는 버전은 0
 * @param lockExit  잠금에서 나온 시각. 잠금이 없는 버전은 0
 *
 * <p>잠금 구간은 잠금이 있는 버전(V2, V3, V4, P2)에서만 채워진다 (0이면 없음).
 * InvariScale 은 이 구간이 '차례로 지났는데도 여러 건 성공'했는지를 보고 V4(커밋 전 풀림)를 알아낸다.
 */
public record OrderResult(boolean success, Long orderId, long lockEnter, long lockExit) {

    /** 성공 결과 (잠금 구간은 아직 없음 — 잠금이 있는 버전은 withLock 으로 덧붙인다) */
    static OrderResult success(Long orderId) { return new OrderResult(true, orderId, 0, 0); }

    /** 실패 결과. 주문에서는 '품절', 결제에서는 '이미 결제됨'을 뜻한다 */
    static OrderResult outOfStock() { return new OrderResult(false, null, 0, 0); }

    /** 같은 결과에 잠금 구간을 붙인 새 값을 만든다 (record 는 값을 바꿀 수 없으므로 새로 만든다) */
    OrderResult withLock(long enter, long exit) { return new OrderResult(success, orderId, enter, exit); }
}

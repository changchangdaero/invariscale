package kr.ac.mju.invariscale.app;

import java.net.InetAddress;
import java.net.UnknownHostException;
import java.util.LinkedHashMap;
import java.util.Map;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

/**
 * 실험용 앱의 HTTP 입구. InvariScale 실행기가 nginx 를 거쳐 이 주소들로 요청을 보낸다.
 *
 * <pre>
 *   POST /orders    {"productId": 1}                  재고 1개 주문    → 201 ORDERED / 409 OUT_OF_STOCK
 *   POST /payments  {"orderId": 100, "amount": 10000} 주문 결제        → 201 PAID    / 409 ALREADY_PAID
 *   GET  /health                                       준비 확인용      → serverId, 현재 버전
 * </pre>
 *
 * <p>모든 응답에 "증거용 헤더"를 붙인다. 실행기는 이 헤더로 어느 서버가 언제 처리했고
 * 잠금 구간이 언제였는지 기록한다 (InvariScale 의 sender.py 가 읽는다).
 *
 * <pre>
 *   X-Server-Id       처리한 서버의 호스트명 (Docker 에서는 컨테이너마다 다름)
 *   X-Lock-Mode       지금 버전 (none, sync, … / none, sync, unique)
 *   X-Start-Us        처리 시작 시각 (epoch 마이크로초)
 *   X-End-Us          처리 끝 시각
 *   X-Lock-Enter-Us   잠금에 들어간 시각 (잠금이 있는 버전만)
 *   X-Lock-Exit-Us    잠금에서 나온 시각 (잠금이 있는 버전만)
 * </pre>
 *
 * <p>참고: 실제 서비스 앱에는 이런 헤더가 없다. 잠금 헤더가 없으면 InvariScale 은
 * "막는 장치 없음"과 "커밋 전 풀림"을 구분하지 못하고 둘 중 하나로 판정한다 (c2_unknown 또는 no_guard).
 */
@RestController
public class OrderController {

    /** POST /orders 요청 본문 */
    public record OrderRequest(long productId) {}

    /** POST /payments 요청 본문 */
    public record PaymentRequest(long orderId, int amount) {}

    private final OrderService orderService;
    private final PaymentService paymentService;
    /** 이 서버의 이름. 서버 3대 조건에서 어느 서버가 처리했는지 구분하는 데 쓴다 */
    private final String serverId;

    public OrderController(OrderService orderService, PaymentService paymentService) throws UnknownHostException {
        this.orderService = orderService;
        this.paymentService = paymentService;
        this.serverId = InetAddress.getLocalHost().getHostName(); // 컨테이너마다 다름
    }

    /** 재고 1개 주문. 처리 시작 시각을 먼저 재고, 끝 시각은 respond() 에서 잰다 */
    @PostMapping("/orders")
    public ResponseEntity<Map<String, Object>> order(@RequestBody OrderRequest request) {
        long start = Clock.micros();
        OrderResult result = orderService.place(request.productId());
        return respond(result, start, orderService.lockMode(), "ORDERED", "OUT_OF_STOCK", "orderId");
    }

    /** 주문 결제. 응답 모양은 주문과 같고 문구만 다르다 */
    @PostMapping("/payments")
    public ResponseEntity<Map<String, Object>> pay(@RequestBody PaymentRequest request) {
        long start = Clock.micros();
        OrderResult result = paymentService.pay(request.orderId(), request.amount());
        return respond(result, start, paymentService.payMode(), "PAID", "ALREADY_PAID", "paymentId");
    }

    /**
     * 실행기가 증거로 쓰는 값: 어느 서버가, 언제 처리했고, 잠금 구간은 언제였나.
     *
     * @param result     서비스 처리 결과
     * @param start      처리 시작 시각 (마이크로초)
     * @param mode       지금 버전 이름
     * @param okText     성공 시 본문 문구
     * @param rejectText 거절 시 본문 문구
     * @param idName     본문에서 번호를 담을 키 이름 (orderId / paymentId)
     * @return 성공이면 201, 거절이면 409
     */
    private ResponseEntity<Map<String, Object>> respond(OrderResult result, long start, String mode,
                                                        String okText, String rejectText, String idName) {
        long end = Clock.micros();
        HttpHeaders headers = new HttpHeaders();
        headers.add("X-Server-Id", serverId);
        headers.add("X-Lock-Mode", mode);
        headers.add("X-Start-Us", Long.toString(start));
        headers.add("X-End-Us", Long.toString(end));
        // 잠금이 없는 버전(V1, F1, P1, P3)은 잠금 헤더를 보내지 않는다. 0 은 '기록 없음'이라는 뜻이다.
        if (result.lockEnter() > 0) {
            headers.add("X-Lock-Enter-Us", Long.toString(result.lockEnter()));
            headers.add("X-Lock-Exit-Us", Long.toString(result.lockExit()));
        }

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("result", result.success() ? okText : rejectText);
        body.put(idName, result.orderId());
        // 201/409 는 사람이 보기 위한 것이고, InvariScale 의 판정은 응답이 아니라 DB 상태로 한다
        HttpStatus status = result.success() ? HttpStatus.CREATED : HttpStatus.CONFLICT;
        return ResponseEntity.status(status).headers(headers).body(body);
    }

    /**
     * 준비 확인용. InvariScale 은 nginx 를 거쳐 이 주소를 여러 번 불러서
     * 서로 다른 serverId 가 서버 수만큼 보이면 "서버 N대 모두 준비됨"으로 본다 (stack.py).
     */
    @GetMapping("/health")
    public Map<String, String> health() {
        return Map.of("status", "UP", "serverId", serverId,
                "lockMode", orderService.lockMode(), "payMode", paymentService.payMode());
    }
}

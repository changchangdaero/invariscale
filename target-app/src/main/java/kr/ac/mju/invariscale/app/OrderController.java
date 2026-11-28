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

@RestController
public class OrderController {

    public record OrderRequest(long productId) {}

    public record PaymentRequest(long orderId, int amount) {}

    private final OrderService orderService;
    private final PaymentService paymentService;
    private final String serverId;

    public OrderController(OrderService orderService, PaymentService paymentService) throws UnknownHostException {
        this.orderService = orderService;
        this.paymentService = paymentService;
        this.serverId = InetAddress.getLocalHost().getHostName(); // 컨테이너마다 다름
    }

    @PostMapping("/orders")
    public ResponseEntity<Map<String, Object>> order(@RequestBody OrderRequest request) {
        long start = Clock.micros();
        OrderResult result = orderService.place(request.productId());
        return respond(result, start, orderService.lockMode(), "ORDERED", "OUT_OF_STOCK", "orderId");
    }

    @PostMapping("/payments")
    public ResponseEntity<Map<String, Object>> pay(@RequestBody PaymentRequest request) {
        long start = Clock.micros();
        OrderResult result = paymentService.pay(request.orderId(), request.amount());
        return respond(result, start, paymentService.payMode(), "PAID", "ALREADY_PAID", "paymentId");
    }

    /** 실행기가 증거로 쓰는 값: 어느 서버가, 언제 처리했고, 잠금 구간은 언제였나 */
    private ResponseEntity<Map<String, Object>> respond(OrderResult result, long start, String mode,
                                                        String okText, String rejectText, String idName) {
        long end = Clock.micros();
        HttpHeaders headers = new HttpHeaders();
        headers.add("X-Server-Id", serverId);
        headers.add("X-Lock-Mode", mode);
        headers.add("X-Start-Us", Long.toString(start));
        headers.add("X-End-Us", Long.toString(end));
        if (result.lockEnter() > 0) {
            headers.add("X-Lock-Enter-Us", Long.toString(result.lockEnter()));
            headers.add("X-Lock-Exit-Us", Long.toString(result.lockExit()));
        }

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("result", result.success() ? okText : rejectText);
        body.put(idName, result.orderId());
        HttpStatus status = result.success() ? HttpStatus.CREATED : HttpStatus.CONFLICT;
        return ResponseEntity.status(status).headers(headers).body(body);
    }

    @GetMapping("/health")
    public Map<String, String> health() {
        return Map.of("status", "UP", "serverId", serverId,
                "lockMode", orderService.lockMode(), "payMode", paymentService.payMode());
    }
}

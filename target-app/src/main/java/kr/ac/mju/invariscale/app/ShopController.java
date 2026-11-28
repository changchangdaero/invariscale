package kr.ac.mju.invariscale.app;

import java.net.InetAddress;
import java.net.UnknownHostException;
import java.util.LinkedHashMap;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

/**
 * CI 시연용 주문 API (POST /shop/orders). ShopOrderService 를 부른다.
 *
 * <p>실제 서비스 앱처럼 잠금 구간 헤더는 보내지 않는다. InvariScale 은 DB 쿼리 기록만으로 원인을 판정한다.
 * 응답 헤더 X-Server-Id 는 리포트에서 "어느 서버가 처리했나"를 보여 주는 용도로만 남긴다
 * (로드밸런서 뒤의 서비스라면 보통 이미 비슷한 헤더나 로그가 있다).
 */
@RestController
public class ShopController {

    /** 요청 본문: {"productId": 1} */
    public record ShopOrderRequest(long productId) {}

    private final ShopOrderService shopOrderService;
    private final String serverId;

    public ShopController(ShopOrderService shopOrderService) throws UnknownHostException {
        this.shopOrderService = shopOrderService;
        this.serverId = InetAddress.getLocalHost().getHostName(); // 컨테이너마다 다름
    }

    /** 주문. 성공 201 ORDERED, 품절 409 OUT_OF_STOCK */
    @PostMapping("/shop/orders")
    public ResponseEntity<Map<String, Object>> order(@RequestBody ShopOrderRequest request) {
        OrderResult result = shopOrderService.place(request.productId());
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("result", result.success() ? "ORDERED" : "OUT_OF_STOCK");
        body.put("orderId", result.orderId());
        return ResponseEntity.status(result.success() ? HttpStatus.CREATED : HttpStatus.CONFLICT)
                .header("X-Server-Id", serverId)
                .body(body);
    }
}

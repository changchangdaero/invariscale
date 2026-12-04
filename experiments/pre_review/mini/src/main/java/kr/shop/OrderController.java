package kr.shop;
import java.net.InetAddress;
import java.util.Map;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
@RestController
public class OrderController {
    public record OrderRequest(long productId) {}
    private final OrderService orderService;
    private final String serverId;
    public OrderController(OrderService orderService) throws Exception {
        this.orderService = orderService;
        this.serverId = InetAddress.getLocalHost().getHostName();
    }
    @PostMapping("/orders")
    public ResponseEntity<Map<String, Object>> order(@RequestBody OrderRequest req) {
        Long orderId = orderService.place(req.productId());
        if (orderId == null) {
            return ResponseEntity.status(409).header("X-Server-Id", serverId).body(Map.of("result", "OUT_OF_STOCK"));
        }
        return ResponseEntity.status(201).header("X-Server-Id", serverId).body(Map.of("orderId", orderId));
    }
    @GetMapping("/health")
    public Map<String, Object> health() { return Map.of("serverId", serverId); }
}

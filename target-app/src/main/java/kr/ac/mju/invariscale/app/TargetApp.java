package kr.ac.mju.invariscale.app;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

/**
 * InvariScale 실험용 쇼핑 앱의 시작점.
 *
 * <p>이 앱은 도구 자체가 아니라 도구가 검사할 '대상'이다.
 * 재고 주문(/orders)과 결제(/payments) 두 기능에 일부러 동시성 결함을 심은 버전들이 있고,
 * 환경 변수(LOCK_MODE, PAY_MODE)로 버전을 고른다. 버전별 설명은 OrderService, PaymentService 에 있다.
 *
 * <p>Docker 이미지로 만들어(Dockerfile) docker-compose.yml 에서 1대 또는 3대로 띄운다.
 */
@SpringBootApplication
public class TargetApp {
    public static void main(String[] args) {
        SpringApplication.run(TargetApp.class, args);
    }
}

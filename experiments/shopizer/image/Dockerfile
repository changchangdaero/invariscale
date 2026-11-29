# 실험 A1 용 Shopizer 이미지: 공식 저장소 3.2.7 브랜치(최신) 그대로 + 알려진 버그 수정 1줄만 적용
#
# 적용한 수정 (업스트림 PR #1116 의 재고 차감 부분, 아직 머지되지 않음):
#   OrderServiceImpl.process 가 재고를 줄일 상품을 ORDER_PRODUCT 행 번호로 찾는 버그
#     productService.getById(orderProduct.getId())
#   → SKU 로 찾도록
#     productService.getBySku(orderProduct.getSku(), store, store.getDefaultLanguage())
#   이 버그 때문에 두 번째 주문부터 결제가 실패하거나(해당 번호의 상품 없음) 다른 상품의 재고가 줄어든다.
#
# 고치지 않은 것 (= 이번 실험이 보려는 것):
#   - 결제 시점의 재고 확인이 주석 처리되어 있음 (장바구니 담을 때만 확인)
#   - 재고를 읽고 → 빼고 → 저장하는 방식 (잠금 없음)

FROM maven:3.8.8-eclipse-temurin-11 AS build
RUN apt-get update -qq && apt-get install -y -qq git > /dev/null
WORKDIR /src
RUN git clone --depth 1 --branch 3.2.7 https://github.com/shopizer-ecommerce/shopizer.git .
RUN sed -i 's#Product p = productService.getById(orderProduct.getId());#Product p = productService.getBySku(orderProduct.getSku(), store, store.getDefaultLanguage());#' \
      sm-core/src/main/java/com/salesmanager/core/business/services/order/OrderServiceImpl.java \
 && grep -q "getBySku(orderProduct.getSku()" sm-core/src/main/java/com/salesmanager/core/business/services/order/OrderServiceImpl.java
RUN mvn -q -B -DskipTests -Dmaven.javadoc.skip=true package -pl sm-shop -am

FROM eclipse-temurin:11-jre
RUN apt-get update -qq && apt-get install -y -qq wget > /dev/null && rm -rf /var/lib/apt/lists/*
COPY --from=build /src/sm-shop/target/shopizer.jar /opt/app/shopizer.jar
EXPOSE 8080
CMD ["java", "-jar", "/opt/app/shopizer.jar"]

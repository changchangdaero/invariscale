# 실험 A1 용 Shopizer 이미지: 공식 Docker 이미지(shopizerecomm/shopizer, 3.2.0) 그대로 + 클래스 1개만 교체
#
# 교체한 것 (업스트림 PR #1116 의 재고 차감 부분, 아직 머지되지 않음):
#   OrderServiceImpl.process 가 재고를 줄일 상품을 ORDER_PRODUCT 행 번호로 찾는 버그
#     productService.getById(orderProduct.getId())
#   → SKU 로 찾도록
#     productService.getBySku(orderProduct.getSku(), store, store.getDefaultLanguage())
#   이 버그 때문에 두 번째 주문부터 결제가 실패하거나(그 번호의 상품 없음) 다른 상품의 재고가 줄어든다.
#
# 고치지 않은 것 (= 이번 실험이 보려는 것):
#   - 결제 시점의 재고 확인이 주석 처리되어 있음 (장바구니 담을 때만 확인)
#   - 재고를 읽고 → 빼고 → 저장하는 방식 (잠금 없음)
#
# 왜 소스 전체를 빌드하지 않나
#   3.2.0 브랜치는 그대로는 컴파일되지 않고(sm-shop 의 변수 중복 선언), 3.2.7 은 JAR 로 실행하면
#   검색 모듈이 시작에 실패한다. 그래서 공식 JAR 안의 sm-core 에서 이 클래스 하나만 다시 컴파일해 바꿔 넣는다.

FROM shopizerecomm/shopizer:latest AS official

FROM eclipse-temurin:11-jdk AS patch
RUN apt-get update -qq && apt-get install -y -qq unzip zip curl > /dev/null
WORKDIR /w
COPY --from=official /opt/app/shopizer.jar shopizer.jar
RUN mkdir app && cd app && unzip -q ../shopizer.jar
# 3.2.0 브랜치의 원본 소스 한 파일을 받아 한 줄만 고친다
RUN curl -sfL -o OrderServiceImpl.java \
      https://raw.githubusercontent.com/shopizer-ecommerce/shopizer/3.2.0/sm-core/src/main/java/com/salesmanager/core/business/services/order/OrderServiceImpl.java \
 && sed -i 's#Product p = productService.getById(orderProduct.getId());#Product p = productService.getBySku(orderProduct.getSku(), store, store.getDefaultLanguage());#' OrderServiceImpl.java \
 && grep -q "getBySku(orderProduct.getSku()" OrderServiceImpl.java
# 공식 JAR 의 라이브러리들로 컴파일 (같은 버전의 클래스들과 맞물리게)
RUN mkdir classes && javac -nowarn -encoding UTF-8 -proc:none -cp "app/BOOT-INF/lib/*" -d classes OrderServiceImpl.java
# sm-core JAR 안의 클래스를 바꾸고, 바깥 JAR 에 다시 넣는다 (Spring Boot 는 안쪽 JAR 를 압축하지 않은 채(-0) 둬야 읽는다)
RUN mkdir core && cd core && unzip -q ../app/BOOT-INF/lib/sm-core-3.2.0.jar \
 && cp -r ../classes/. . \
 && rm ../app/BOOT-INF/lib/sm-core-3.2.0.jar && zip -q -r ../app/BOOT-INF/lib/sm-core-3.2.0.jar . \
 && cd ../app && zip -q -r -0 ../shopizer-patched.jar META-INF && zip -q -r -0 ../shopizer-patched.jar . -x 'META-INF/*'

FROM shopizerecomm/shopizer:latest
COPY --from=patch /w/shopizer-patched.jar /opt/app/shopizer.jar

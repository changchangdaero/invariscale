# 힌트 없는 작은 주문 앱. 의존성은 먼저 받아 캐시하고, 버전별로 소스만 바꿔 다시 빌드한다
FROM gradle:8.14-jdk17 AS build
WORKDIR /src
COPY settings.gradle build.gradle ./
RUN gradle dependencies --no-daemon -q > /dev/null || true
COPY src ./src
RUN gradle bootJar --no-daemon -q && cp build/libs/*.jar /app.jar
FROM eclipse-temurin:17-jre
COPY --from=build /app.jar /app.jar
ENTRYPOINT ["java", "-jar", "/app.jar"]

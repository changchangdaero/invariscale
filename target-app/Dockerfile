# 빌드: 로컬에 Gradle이 없어도 되도록 컨테이너 안에서 빌드한다
FROM gradle:8.14-jdk17 AS build
WORKDIR /src
COPY settings.gradle build.gradle ./
RUN gradle dependencies --no-daemon -q > /dev/null || true
COPY src ./src
RUN gradle bootJar --no-daemon -q

FROM eclipse-temurin:17-jre
COPY --from=build /src/build/libs/target-app-0.1.0.jar /app.jar
EXPOSE 8080
ENTRYPOINT ["java", "-jar", "/app.jar"]

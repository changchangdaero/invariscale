# 실험용 앱 이미지. docker-compose.yml 의 app 서비스가 이 파일로 빌드한다.
# 두 단계(multi-stage)로 나눈다: 빌드 도구가 든 큰 이미지에서 jar 를 만들고,
# 실행에는 JRE 만 든 작은 이미지를 쓴다.

# 빌드: 로컬에 Gradle이 없어도 되도록 컨테이너 안에서 빌드한다
FROM gradle:8.14-jdk17 AS build
WORKDIR /src
# 의존성 목록 파일만 먼저 복사해 의존성을 받아 둔다.
# 소스만 바뀌었을 때 Docker 가 이 단계를 캐시에서 재사용해 다시 받지 않는다.
COPY settings.gradle build.gradle ./
RUN gradle dependencies --no-daemon -q > /dev/null || true
COPY src ./src
RUN gradle bootJar --no-daemon -q

# 실행: 만든 jar 하나만 가져와 실행한다
FROM eclipse-temurin:17-jre
COPY --from=build /src/build/libs/target-app-0.1.0.jar /app.jar
EXPOSE 8080
ENTRYPOINT ["java", "-jar", "/app.jar"]

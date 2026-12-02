# syntax=docker/dockerfile:1
FROM eclipse-temurin:21-jdk-jammy@sha256:d8f38a1b0dd10ea48bfdd161614157d29ef6154ca86371446dcd54cadcda8faf AS build
WORKDIR /workspace
COPY app/back/gradlew app/back/build.gradle app/back/settings.gradle app/back/gradle.lockfile ./
COPY app/back/gradle ./gradle
COPY app/back/src/main ./src/main
RUN chmod +x gradlew && ./gradlew --no-daemon bootJar

FROM eclipse-temurin:21-jre-jammy@sha256:a1f290685211bdddc1bae17d9de360807e6e2c21db84111d9420416786905e9c
WORKDIR /app
RUN groupadd --gid 10001 paymentlab && useradd --uid 10001 --gid 10001 --no-create-home paymentlab
COPY --from=build /workspace/build/libs/payment-tx-lab-0.1.0.jar ./application.jar
USER 10001:10001
EXPOSE 8080
ENTRYPOINT ["java", "-XX:MaxRAMPercentage=70.0", "-jar", "/app/application.jar"]


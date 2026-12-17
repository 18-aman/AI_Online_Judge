FROM eclipse-temurin:17-jdk-jammy
ARG RELEASE=https://github.com/JetBrains/kotlin/releases/download/v2.2.21/kotlin-compiler-2.2.21.zip
WORKDIR /opt
RUN curl -fsSL --retry 3 --retry-all-errors --connect-timeout 15 "$RELEASE" -o compiler.zip && \
    curl -fsSL --retry 3 --retry-all-errors --connect-timeout 15 "$RELEASE.sha256" -o checksum && \
    echo "$(cut -c1-64 checksum)  compiler.zip" | sha256sum -c - && \
    jar xf compiler.zip && chmod +x kotlinc/bin/kotlinc && rm compiler.zip checksum

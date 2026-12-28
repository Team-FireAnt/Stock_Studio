# 그래프 서버. 빌드한 실행 파일만 작은 이미지에 옮긴다.
FROM rust:1.100-slim-trixie AS build
WORKDIR /build
COPY Cargo.toml Cargo.lock ./
COPY src src
# 같은 컴퓨터에서 틱 수집기가 돈다. 하나씩, 가장 낮은 우선순위로 빌드한다.
RUN nice -n 19 cargo build --release --locked --jobs 1

FROM debian:trixie-slim
COPY --from=build /build/target/release/graph-server /usr/local/bin/
USER nobody
ENTRYPOINT ["graph-server"]

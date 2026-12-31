# VM 실행 파일만 담은 이미지. 시세 서버 이미지가 이 파일을 복사해 간다. 쓰는 법: ../spec/stream.md
# Alpine에서 만든 실행 파일은 다른 라이브러리가 필요 없어서 어떤 리눅스 이미지에 넣어도 켜진다.
FROM rust:1-alpine AS build
WORKDIR /vm
COPY Cargo.toml Cargo.lock ./
COPY src ./src
RUN cargo build --release --locked --bin alchemy-vm

FROM scratch
COPY --from=build /vm/target/release/alchemy-vm /alchemy-vm
ENTRYPOINT ["/alchemy-vm"]

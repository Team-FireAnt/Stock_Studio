#!/bin/sh
# 서버가 쓰는 두 프로그램과 브라우저가 쓰는 wasm을 만든다.
#   target/release/alchemy-compiler, target/release/alchemy-vm, browser/alchemy.wasm
# Rust와 wasm32-unknown-unknown 타깃이 있어야 한다(README.md의 "준비").
set -eu
cd "$(dirname "$0")"

jobs="${JOBS:-4}"
target="${CARGO_TARGET_DIR:-target}"
# 만든 사람의 폴더 이름이 결과에 남지 않게 한다. 이 저장소는 공개다.
hide_paths="--remap-path-prefix=$PWD=alchemy --remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}=cargo --remap-path-prefix=${RUSTUP_HOME:-$HOME/.rustup}=rustup"

RUSTFLAGS="$hide_paths" cargo build --release --locked -j "$jobs" --workspace --bins

RUSTFLAGS="$hide_paths" cargo rustc --release --locked -j "$jobs" -p alchemy-vm --lib \
  --crate-type cdylib --target wasm32-unknown-unknown
# 화면이 읽는 중에 반만 적힌 파일을 보지 않게 옆에 적고 이름을 바꾼다.
install -m 644 "$target/wasm32-unknown-unknown/release/alchemy_vm.wasm" browser/alchemy.wasm.new
mv browser/alchemy.wasm.new browser/alchemy.wasm

ls -l "$target/release/alchemy-compiler" "$target/release/alchemy-vm" browser/alchemy.wasm

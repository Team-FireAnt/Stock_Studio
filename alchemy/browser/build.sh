#!/bin/sh
# 브라우저용 VM(alchemy.wasm)을 만든다. VM 코드를 고쳤으면 다시 실행해서 함께 커밋한다.
# 처음 한 번은 rustup target add wasm32-unknown-unknown 이 필요하다.
set -eu
cd "$(dirname "$0")/../vm"

# 만든 사람의 폴더 이름이 파일에 남지 않게 지운다.
cargo_home="${CARGO_HOME:-$HOME/.cargo}"
export RUSTFLAGS="--remap-path-prefix=$cargo_home=/cargo --remap-path-prefix=$PWD=/vm -C strip=symbols"

cargo rustc --release --locked --lib --crate-type cdylib --target wasm32-unknown-unknown
cp target/wasm32-unknown-unknown/release/alchemy_vm.wasm ../browser/alchemy.wasm

# Alchemy 설치 요구사항

컴파일러·VM과 회귀 테스트에 Rust와 Cargo를 사용한다. 첫 빌드에서 Unicode 식별자·정규화용 크레이트를 가져오며, 캐시에 받은 뒤에는 `--offline`으로 빌드할 수 있다.

| 설치 도구 | 필요한 이유 |
| --- | --- |
| Rust 안정 버전과 Cargo | Rust 컴파일러와 VM을 빌드한다. `rustup`으로 설치하면 Cargo가 함께 설치된다. [Rust 설치](https://rust-lang.org/tools/install/) |
| 운영체제의 링커 | Windows에서 Rust 기본 MSVC 도구 체인을 쓸 때는 Visual Studio Build Tools의 **Desktop development with C++** 워크로드와 Windows SDK가 필요하다. Rustup 설치 중 안내가 나오면 함께 설치한다. [Windows Rust 설치 요구사항](https://rust-lang.org/tools/install/#windows-considerations) |

Windows에서 확인한 환경은 Rust/Cargo **1.100.1**이다. 설치 후 새 터미널에서 다음 명령이 버전을 출력하는지 확인한다.

```powershell
rustc --version
cargo --version
```

## 설치 확인

저장소 루트에서 `alchemy` 폴더로 이동해 예제 전략을 컴파일하고 재생한다.

```powershell
cd alchemy
cargo build --locked --manifest-path vm/Cargo.toml --bins
cargo run --locked --manifest-path vm/Cargo.toml -- examples/first_signal.alc examples/five-bars.tsv
cargo test --locked --manifest-path vm/Cargo.toml
```

재생 결과에서 네 번째 봉에만 `above_avg_close` 신호가 나오고, 통합 테스트가 통과하면 개발 환경이 준비된 것이다. 예제 전략과 시세는 저장소에 포함되어 있다.

전략 수정, 모의 주문 예제와 시세 입력 형식은 [Alchemy 실행 가이드](README.md)를 참고한다.

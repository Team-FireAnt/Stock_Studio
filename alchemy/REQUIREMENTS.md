# Alchemy 설치 요구사항

현재 Alchemy는 **Python 표준 라이브러리와 Rust 표준 라이브러리만 사용**한다. `pip install` 단계가 없고 Rust 외부 크레이트도 없다.

| 설치 도구 | 필요한 이유 |
| --- | --- |
| Python 3.10 이상 | `.alc` 전략을 컴파일하고 통합 테스트를 실행한다. Windows에서 설치할 때 `python`을 PATH에 추가한다. [Python 다운로드](https://www.python.org/downloads/) |
| Rust 안정 버전과 Cargo | Rust VM을 빌드한다. `rustup`으로 설치하면 Cargo가 함께 설치된다. [Rust 설치](https://rust-lang.org/tools/install/) |
| 운영체제의 링커 | Windows에서 Rust 기본 MSVC 도구 체인을 쓸 때는 Visual Studio Build Tools의 **Desktop development with C++** 워크로드와 Windows SDK가 필요하다. Rustup 설치 중 안내가 나오면 함께 설치한다. [Windows Rust 설치 요구사항](https://rust-lang.org/tools/install/#windows-considerations) |

Windows에서 확인한 환경은 Python **3.12.4**와 Rust/Cargo **1.100.1**이다. 설치 후 새 터미널에서 다음 명령이 모두 버전을 출력하는지 확인한다.

```powershell
python --version
rustc --version
cargo --version
```

## 설치 확인

저장소 루트에서 `alchemy` 폴더로 이동해 예제 전략을 컴파일하고 재생한다.

```powershell
cd alchemy
python -m compiler compile examples/first_signal.alc -o examples/first_signal.albc
cargo run --offline --manifest-path vm/Cargo.toml -- examples/first_signal.albc examples/five-bars.tsv
python -m unittest discover -s tests -v
```

재생 결과에서 네 번째 봉에만 `above_avg_close` 신호가 나오고, 통합 테스트 5개가 통과하면 개발 환경이 준비된 것이다. 예제에 필요한 시세는 저장소에 포함되어 있다. 도구 설치 후에는 `--offline`으로 빌드할 수 있다.

전략 수정, 모의 주문 예제와 시세 입력 형식은 [Alchemy 실행 가이드](README.md)를 참고한다.

"""파이썬 VM과 러스트 VM의 속도를 비교한다. alchemy 폴더에서 실행: python bench/run.py"""
import os
from pathlib import Path
import random
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from compiler.codegen import compile_source

BARS = 97_500  # 1분봉 하루 390개 x 250일, 한 종목 약 1년치
REPEAT = 5
G = "guard { stop_loss = 3% }\n"
STRATEGIES = {
    "간단 (평균선 1개)": """on candle(1m) {
    ma = sma(close, 20)
    plot(ma)
}
""",
    "보통 (돌파 매매)": G + """on candle(1m) {
    ma = sma(close, 20)
    prior_high = highest(high[1], 20)
    busy = volume >= sma(volume[1], 20) * 2
    if close > prior_high and busy { buy(10주) }
    if crosses_below(close, ma) { sell(10주) }
}
""",
    "복잡 (평균선 20개)": G + "on candle(1m) {\n"
        + "".join(f"    a{n} = sma(close, {n * 5})\n" for n in range(1, 21))
        + "    if " + " and ".join(f"a{n} > a{n + 1}" for n in range(1, 20)) + " { buy(10주) }\n"
        + "    if a1 < a2 { sell(10주) }\n}\n",
}


def make_bars(path):
    rng, price = random.Random(7), 50_000
    with open(path, "w", encoding="utf-8") as file:
        file.write("bar_close_time\topen\thigh\tlow\tclose\tvolume\n")
        for i in range(1, BARS + 1):
            start = price
            price = max(1_000, start + rng.randint(-200, 200))
            high, low = max(start, price) + rng.randint(0, 50), min(start, price) - rng.randint(0, 50)
            file.write(f"{i * 60}\t{start}\t{high}\t{low}\t{price}\t{rng.randint(100, 20_000)}\n")


def measure(command):
    times = []
    for _ in range(REPEAT):
        begin = time.perf_counter()
        done = subprocess.run(command, capture_output=True, check=True)
        times.append(time.perf_counter() - begin)
    return statistics.median(times), done.stdout.replace(b"\r\n", b"\n")


def main():
    manifest = str(ROOT / "vm" / "Cargo.toml")
    subprocess.run(["cargo", "build", "--release", "--offline", "--manifest-path", manifest],
                   check=True, capture_output=True)
    rust = str(ROOT / "vm" / "target" / "release" / ("alchemy-vm.exe" if os.name == "nt" else "alchemy-vm"))
    with tempfile.TemporaryDirectory() as folder:
        module, bars = f"{folder}/s.albc", f"{folder}/b.tsv"
        make_bars(bars)
        print(f"봉 {BARS:,}개, {REPEAT}번 잰 중간값, Python {sys.version.split()[0]}\n")
        for name, source in STRATEGIES.items():
            compile_times = []
            for _ in range(200):
                begin = time.perf_counter()
                code = compile_source(source)
                compile_times.append(time.perf_counter() - begin)
            Path(module).write_text(code, encoding="utf-8")
            py, py_out = measure([sys.executable, str(ROOT / "bench" / "py_vm.py"), module, bars])
            rs, rs_out = measure([rust, module, bars])
            same = "같음" if py_out == rs_out else "다름!"
            print(f"[{name}]  결과 {same}")
            print(f"  컴파일(파이썬)  {statistics.median(compile_times) * 1000:8.2f} ms")
            print(f"  VM 파이썬       {py:8.2f} 초   봉 하나 {py / BARS * 1e6:6.1f} µs")
            print(f"  VM 러스트       {rs:8.2f} 초   봉 하나 {rs / BARS * 1e6:6.1f} µs")
            print(f"  러스트가 {py / rs:.1f}배 빠름\n")


if __name__ == "__main__":
    main()

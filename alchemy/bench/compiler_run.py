"""파이썬 컴파일러와 러스트 컴파일러를 비교한다. alchemy 폴더에서 실행: python bench/compiler_run.py"""
import multiprocessing as mp
import os
from pathlib import Path
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "bench"))
from compiler.codegen import compile_source
from run import STRATEGIES

CRATE = ROOT / "bench" / "rust_compiler"
RUST = CRATE / "target" / "release" / ("alchemy-compiler-bench.exe" if os.name == "nt" else "alchemy-compiler-bench")
CORES = os.cpu_count() or 1
BURSTS = [100, 1_000, 10_000]


def python_compile(source):
    try:
        return compile_source(source)
    except ValueError as error:
        return str(error)


def check_same(folder):
    """정상 전략과 일부러 망가뜨린 전략을 두 컴파일러에 넣고 결과를 비교한다."""
    rng = random.Random(11)
    seeds = list(STRATEGIES.values()) + [p.read_text(encoding="utf-8") for p in (ROOT / "examples").glob("*.alc")]
    seeds.append("""guard { stop_loss = 2.5% }
on candle(3m) {
    // 여러 문법을 한 번에
    limit = 3만원 + 5천원 * 2
    big = traded_value >= 1.5억 and not (volume / sma(volume[1], 5) < 0.5)
    signal kospi = market.name == "KOSPI" or stock.ticker != "005930"
    signal calc = -close[2] + high * 3% > low - limit or crosses_above(sma(close, 3), close[1])
    plot((high + low) / 2)
    if big and change_from_prev_close_pct >= 3% { buy(1만주) }
    if lowest(low, 5)[1] > close { sell(10shares) }
}
""")
    pieces = ["(", ")", "[", "]", "{", "}", "+", "-", "*", "/", ">", ">=", "==", "=", ",", ".", "\n", " ", "//", "!", "\"",
              "0", "7", "10주", "3%", "3만원", "1.5주", "01", "1.", "5m", "close", "volume", "traded_value", "sma", "plot",
              "buy", "if", "not", "and", "or", "signal", "guard", "on", "true", "x", "주", "99999999999999억", "0.0000001"]
    sources = list(seeds)
    for _ in range(20_000):
        text = rng.choice(seeds)
        for _ in range(rng.randint(1, 3)):
            i = rng.randrange(len(text) + 1)
            text = text[:i] + rng.choice(["", rng.choice(pieces)]) + text[i + rng.choice([0, 1, 1, 3]):]
        sources.append(text)
    path = Path(folder) / "batch.txt"
    path.write_text("\0".join(sources), encoding="utf-8", newline="")
    rust = subprocess.run([RUST, "batch", path], capture_output=True, check=True).stdout.decode().split("\0")
    ok = 0
    for source, right in zip(sources, rust, strict=True):
        left = python_compile(source)
        if not left.startswith("ALCHEMY"):  # 에러는 위치와 종류만 비교한다
            left, right = (re.match(r"\d+:\d+ \w+", t)[0] if re.match(r"\d+:\d+ \w+", t) else t for t in (left, right))
        else:
            ok += 1
        if left != right:
            raise SystemExit(f"결과가 다릅니다!\n{source}\n파이썬: {left}\n러스트: {right}")
    return len(sources), ok


def worker(source, count, ready, go, out):
    for _ in range(200):
        compile_source(source)
    ready.release()
    go.wait()
    done = []
    for _ in range(count):
        compile_source(source)
        done.append(time.perf_counter_ns())
    out.put(done)


def python_load(source, count, workers):
    ready, go, out = mp.Semaphore(0), mp.Event(), mp.Queue()
    jobs = [mp.Process(target=worker, args=(source, count // workers + (i < count % workers), ready, go, out))
            for i in range(workers)]
    for job in jobs:
        job.start()
    for _ in jobs:
        ready.acquire()
    start = time.perf_counter_ns()
    go.set()
    done = sorted(t - start for _ in jobs for t in out.get())
    for job in jobs:
        job.join()
    return done


def rust_load(path, count, workers):
    out = subprocess.run([RUST, "load", path, str(count), str(workers)], capture_output=True, text=True, check=True)
    return list(map(int, out.stdout.split()))


def pick(times, ratio):
    return times[min(len(times) - 1, int(len(times) * ratio))] / 1e6


def one(times):
    """한 명이 차례로 컴파일할 때, 한 번에 걸린 시간들(ms)."""
    gaps = sorted(b - a for a, b in zip([0] + times, times))
    return pick(gaps, 0.5), pick(gaps, 0.99)


def spawn(command):
    times = []
    for _ in range(20):
        begin = time.perf_counter()
        subprocess.run(command, capture_output=True, check=True, cwd=ROOT)
        times.append((time.perf_counter() - begin) * 1000)
    return statistics.median(times)


def main():
    subprocess.run(["cargo", "build", "--release", "--offline", "--manifest-path", CRATE / "Cargo.toml"],
                   check=True, capture_output=True)
    with tempfile.TemporaryDirectory() as folder:
        total, ok = check_same(folder)
        print(f"결과 비교: 전략 {total:,}개 모두 같음 (정상 {ok:,}개, 에러 {total - ok:,}개)")
        print(f"CPU 코어 {CORES}개, Python {sys.version.split()[0]}\n")

        print("[1] 전략 하나를 컴파일하는 시간 (중간값)")
        paths = {}
        for i, (name, source) in enumerate(STRATEGIES.items()):
            paths[name] = Path(folder) / f"{i}.alc"
            paths[name].write_text(source, encoding="utf-8", newline="")
            (py, _), (rs, _) = one(python_load(source, 2_000, 1)), one(rust_load(paths[name], 2_000, 1))
            print(f"  {name:<14} 파이썬 {py:.3f} ms   러스트 {rs:.4f} ms   {py / rs:.0f}배, {py - rs:.2f} ms 차이")

        name = "보통 (돌파 매매)"
        source, path = STRATEGIES[name], paths[name]
        print(f"\n[2] 저장 요청이 한꺼번에 몰릴 때 (일꾼 {CORES}개, '{name}')")
        for count in BURSTS:
            py, rs = python_load(source, count, CORES), rust_load(path, count, CORES)
            print(f"  {count:>6,}명 동시 저장   마지막 사람이 기다린 시간: 파이썬 {py[-1] / 1e6:7.1f} ms   러스트 {rs[-1] / 1e6:6.1f} ms")

        print(f"\n[3] 다른 일로 CPU가 꽉 찼을 때 컴파일 하나 (방해 프로그램 {CORES * 2}개)")
        noise = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(CORES * 2)]
        try:
            time.sleep(1)
            for label, times in [("파이썬", python_load(source, 5_000, 1)), ("러스트", rust_load(path, 5_000, 1))]:
                gaps = sorted(b - a for a, b in zip([0] + times, times))
                print(f"  {label}   보통 {pick(gaps, .5):.3f} ms   느린 1% {pick(gaps, .99):.3f} ms   최악 {gaps[-1] / 1e6:.1f} ms")
        finally:
            for process in noise:
                process.kill()

        print("\n[4] 명령어로 매번 새로 실행할 때 (프로그램 켜는 시간 포함)")
        print(f"  파이썬 {spawn([sys.executable, '-m', 'compiler', 'disasm', path]):.1f} ms   러스트 {spawn([RUST, 'compile', path]):.1f} ms")


if __name__ == "__main__":
    main()

"""C까지 넣은 비교. 가상머신 없이 기계어로 만드는 방식도 잰다. alchemy 폴더에서 실행: python bench/c_run.py"""
import multiprocessing as mp
import os
from pathlib import Path
import random
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "bench"
sys.path[:0] = [str(ROOT), str(BENCH)]
from compiler.codegen import compile_source
import compiler_run as cr
from gen_native import generate
from run import BARS, STRATEGIES, make_bars

REPEAT = 5
G = "guard { stop_loss = 3% }\n"
CHECKS = list(STRATEGIES.values()) + [p.read_text(encoding="utf-8") for p in (ROOT / "examples").glob("*.alc")] + [
    G + """on candle(1m) {
    limit = 4만원 + 5천원 * 2
    busy = not (volume / sma(volume[1], 3) < 0.7) or crosses_above(sma(close, 3), close[1])
    signal text = market.name == "KOSPI" and stock.ticker != "000660"
    signal calc = -close[2] + high * 3% > low - limit or true and position.return_pct > 1%
    plot((high + low) / 2)
    plot(position.avg_entry_price)
    plot(-change_from_prev_close_pct)
    plot(close * position.shares / 7)
    if busy and change_from_prev_close_pct >= -1% { buy(13주) }
    if lowest(low, 4)[1] > close or crosses_below(close, open) { sell(5주) }
}
"""]


def check_bars(path, seed):
    """빈칸과 큰 등락이 섞인 작은 시세."""
    rng, price = random.Random(seed), 50_000
    names = "bar_close_time stock.ticker market.name open high low close volume prev_day_close".split()
    rows = ["\t".join(names)]
    for i in range(1, 401):
        o, price = price, max(1_000, price + rng.randint(-1_500, 1_500))
        cells = [i * 60, "005930", "KOSPI", o, max(o, price), min(o, price), f"{price}.{rng.randint(1, 9)}",
                 rng.randint(1, 9_999), 50_000]
        rows.append("\t".join("" if k > 2 and rng.random() < 0.02 else str(c) for k, c in enumerate(cells)))
    Path(path).write_text("\n".join(rows) + "\n", encoding="utf-8", newline="")


def output(command):
    return subprocess.run(list(map(str, command)), capture_output=True, check=True).stdout.replace(b"\r\n", b"\n")


def measure(command):
    times = []
    for _ in range(REPEAT):
        begin = time.perf_counter()
        output(command)
        times.append(time.perf_counter() - begin)
    return statistics.median(times)


def cargo(name):
    subprocess.run(["cargo", "build", "--release", "--offline", "--manifest-path", str(name / "Cargo.toml")],
                   check=True, capture_output=True)


def native(module, folder, name):
    source, program = Path(folder) / f"{name}.c", Path(folder) / name
    source.write_text(generate(module), encoding="utf-8")
    begin = time.perf_counter()
    subprocess.run(["cc", "-O2", "-w", "-o", program, source], check=True)
    return program, time.perf_counter() - begin


def main():
    for crate in (ROOT / "vm", BENCH / "rust_vm_fast", BENCH / "rust_compiler"):
        cargo(crate)
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        c_vm, c_compiler = folder / "c_vm", folder / "c_compiler"
        subprocess.run(["cc", "-O2", "-o", c_vm, BENCH / "c" / "vm.c"], check=True)
        subprocess.run(["cc", "-O2", "-pthread", "-o", c_compiler, BENCH / "c" / "compiler.c"], check=True)
        team = ROOT / "vm" / "target" / "release" / "alchemy-vm"
        fast = BENCH / "rust_vm_fast" / "target" / "release" / "alchemy-vm-fast"
        vms = {"파이썬 VM": [sys.executable, BENCH / "py_vm.py"], "러스트 VM (지금 것)": [team],
               "러스트 VM (개선판)": [fast], "C VM": [c_vm]}

        rust_compiler, cr.RUST = cr.RUST, c_compiler
        total, _ = cr.check_same(folder)
        print(f"컴파일러: 전략 {total:,}개에서 C와 파이썬 결과가 모두 같음")
        module, bars = folder / "s.albc", folder / "b.tsv"
        for i, source in enumerate(CHECKS):
            code = compile_source(source)
            module.write_text(code, encoding="utf-8")
            program, _ = native(code, folder, f"check{i}")
            for seed in range(5):
                check_bars(bars, seed)
                want = output([team, module, bars])
                for name, vm in {**vms, "기계어": [program]}.items():
                    if output([*vm, module, bars]) != want:
                        raise SystemExit(f"결과가 다릅니다: {name}\n{source}")
        print(f"실행: 전략 {len(CHECKS)}개 x 시세 5벌에서 다섯 가지 방식의 결과가 모두 같음")
        print(f"CPU 코어 {cr.CORES}개, Python {sys.version.split()[0]}\n")

        make_bars(bars)
        print(f"[1] 실행: 한 종목 1년치 봉 {BARS:,}개, {REPEAT}번 잰 중간값")
        for i, (name, source) in enumerate(STRATEGIES.items()):
            code = compile_source(source)
            module.write_text(code, encoding="utf-8")
            print(f"  {name}")
            for label, vm in vms.items():
                print(f"    {label:<18} {measure([*vm, module, bars]) * 1000:7.0f} ms")
            program, built = native(code, folder, f"run{i}")
            print(f"    {'VM 없이 기계어':<17} {measure([program, module, bars]) * 1000:7.0f} ms   (저장할 때 빌드 {built * 1000:.0f} ms)")

        print("\n[2] 컴파일러: 전략 하나 (중간값)")
        for i, (name, source) in enumerate(STRATEGIES.items()):
            path = folder / f"{i}.alc"
            path.write_text(source, encoding="utf-8", newline="")
            line = [f"파이썬 {cr.one(cr.python_load(source, 2_000, 1))[0]:.3f}"]
            for label, program in (("러스트", rust_compiler), ("C", c_compiler)):
                cr.RUST = program
                line.append(f"{label} {cr.one(cr.rust_load(path, 2_000, 1))[0]:.4f}")
            print(f"  {name:<14} " + "   ".join(line) + " ms")

        source, path = STRATEGIES["보통 (돌파 매매)"], folder / "1.alc"
        print(f"\n[3] 10,000명이 동시에 저장할 때 마지막 사람이 기다린 시간 (일꾼 {cr.CORES}개)")
        line = [f"파이썬 {cr.python_load(source, 10_000, cr.CORES)[-1] / 1e6:.0f}"]
        for label, program in (("러스트", rust_compiler), ("C", c_compiler)):
            cr.RUST = program
            line.append(f"{label} {cr.rust_load(path, 10_000, cr.CORES)[-1] / 1e6:.0f}")
        print("  " + "   ".join(line) + " ms")


if __name__ == "__main__":
    main()

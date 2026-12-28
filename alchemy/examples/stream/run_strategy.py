"""서버에서 Alchemy VM을 켜 두고 봉을 하나씩 넣는 예시.

실행: alchemy 폴더에서 python examples/stream/run_strategy.py 전략.alc 시세.tsv
"""
import json
import subprocess
import sys
from pathlib import Path

VM_PATH = Path(__file__).parents[2] / "vm" / "target" / "release" / "alchemy-vm"


class StrategyRun:
    """전략 하나와 종목 하나를 맡는다. 종목이 둘이면 두 개를 켠다."""

    def __init__(self, strategy_path: str, header: str):
        self._process = subprocess.Popen(
            [VM_PATH, strategy_path, "--stream"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            encoding="utf-8",
        )
        self.ready = self.send(header)

    def send(self, row: str) -> dict:
        """끝난 봉 하나를 넣고 결과를 받는다. ok가 False면 VM은 이미 꺼졌다."""
        try:
            self._process.stdin.write(row + "\n")
            self._process.stdin.flush()
        except BrokenPipeError:
            pass  # 전략이 틀리면 봉을 받기 전에 꺼진다. 이유는 아래에서 읽는다.
        line = self._process.stdout.readline()
        if not line:
            raise RuntimeError("VM이 결과를 내지 않고 꺼졌어요.")
        return json.loads(line)

    def stop(self) -> dict | None:
        """입력을 닫는다. 체결을 기다리던 주문이 있으면 취소된 결과를 돌려준다."""
        rest, _ = self._process.communicate()
        return json.loads(rest) if rest else None


def main() -> None:
    strategy_path, bars_path = sys.argv[1:]
    header, *rows = Path(bars_path).read_text(encoding="utf-8").splitlines()
    run = StrategyRun(strategy_path, header)
    if not run.ready["ok"]:
        sys.exit(run.ready["errors"][0]["message"])
    for row in rows:
        result = run.send(row)
        if not result["ok"]:
            sys.exit(result["errors"][0]["message"])
        if "pending_order" in result:
            print("주문", result["pending_order"]["side"], result["pending_order"]["shares"])
        for fill in result["fills"]:
            print("체결", fill["side"], fill["shares"], fill["price"])
    print("끝", run.stop())


if __name__ == "__main__":
    main()

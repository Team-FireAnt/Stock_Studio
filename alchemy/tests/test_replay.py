"""Run from alchemy/ after building the Rust VM."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from compiler.codegen import compile_source
from compiler.lexer import CompileError


ROOT = Path(__file__).resolve().parents[1]
VM = ROOT / "vm" / "target" / "debug" / ("alchemy-vm.exe" if os.name == "nt" else "alchemy-vm")


class AlchemyReplay(unittest.TestCase):
    def replay(self, source, bars):
        with TemporaryDirectory() as directory:
            module = Path(directory) / "strategy.albc"
            data = Path(directory) / "bars.tsv"
            module.write_text(compile_source(source), encoding="utf-8")
            data.write_text(bars, encoding="utf-8")
            result = subprocess.run([VM, module, data], check=True, capture_output=True,
                                    text=True, encoding="utf-8")
        return [line.split("\t") for line in result.stdout.splitlines()]

    def example(self, strategy, bars):
        return self.replay((ROOT / "examples" / strategy).read_text(encoding="utf-8"),
                           (ROOT / "examples" / bars).read_text(encoding="utf-8"))

    def test_fourth_bar_signal_and_fifth_bar_equality(self):
        rows = self.example("first_signal.alc", "five-bars.tsv")
        self.assertEqual([row[0] for row in rows if row[2] == "signal"], ["4"])
        self.assertEqual([row[4] for row in rows if row[2] == "plot"],
                         ["null", "null", "null", "101", "102"])

    def test_next_open_and_stop_loss(self):
        rows = self.example("stop_loss.alc", "seven-bars.tsv")
        self.assertEqual([(row[0], row[3:]) for row in rows if row[2] == "fill"],
                         [("5", ["buy", "10", "103"]), ("7", ["sell", "10", "98", "-50"])])

    def test_short_circuit_and_precedence(self):
        source = """on bar_close(1m) {
    signal guarded = volume > 0shares and traded_value / volume > close
    signal precedence = 2 + 3 * 4 == 14 and not ((2 + 3) * 4 == 14)
}
"""
        bars = "bar_close_time\tvolume\ttraded_value\tclose\n60\t0\t0\t100\n120\t1\t110\t100\n"
        rows = self.replay(source, bars)
        self.assertEqual([(row[0], row[3]) for row in rows],
                         [("1", "precedence"), ("2", "guarded"), ("2", "precedence")])

    def test_fixed_point_ties(self):
        source = """on bar_close(1m) {
    signal even = 1 / 128 == 0.007812 and 3 / 128 == 0.023438
}
"""
        self.assertEqual(self.replay(source, "bar_close_time\n60\n")[0][3], "even")

    def test_money_variable_and_ratio_comparison(self):
        source = """on candle(1m) {
    threshold = 3만원
    signal up = close > threshold
    signal busy = volume / sma(volume[1], 1) >= 2
}
"""
        bars = "bar_close_time\tclose\tvolume\n60\t29000\t10\n120\t31000\t20\n"
        rows = self.replay(source, bars)
        self.assertEqual([(row[0], row[3]) for row in rows], [("2", "up"), ("2", "busy")])    
    def test_invalid_strategies(self):
        cases = {
            "E_HISTORY": "signal bad = close[-1] > open",
            "E_UNIT": "signal bad = close > 10shares",
            "E_WINDOW": "bad = sma(close, 0)",
            "E_DELIMITER": "bad = sma(close[1), 20)",
            "E_SYNTAX": "signal bad = low < close < high",
            "E_GUARD": "if close > open { buy(10주) }",
        }
        for expected, body in cases.items():
            with self.subTest(body=body), self.assertRaisesRegex(CompileError, expected):
                compile_source(f"on bar_close(1m) {{ {body} }}")

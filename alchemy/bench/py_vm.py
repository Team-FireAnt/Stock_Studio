"""성능 비교용 파이썬 VM. vm/src/engine.rs와 같은 계산을 한다.
사용법: python bench/py_vm.py 전략.albc 봉.tsv
"""
from collections import deque
import sys

SCALE = 1_000_000
TEXT = {"stock.ticker", "stock.exchange", "market.name"}
TIME = {"bar_open_time", "bar_close_time"}


def rounded(num, den):
    """num / den을 반올림한다. 정확히 절반이면 짝수."""
    if den == 0:
        raise ZeroDivisionError("E_ZERO")
    if den < 0:
        num, den = -num, -den
    q, r = divmod(num, den)
    if r * 2 > den or (r * 2 == den and q % 2):
        q += 1
    return q


def fixed(text):
    sign, text = (-1, text[1:]) if text.startswith("-") else (1, text)
    whole, _, frac = text.partition(".")
    return sign * (int(whole) * SCALE + int((frac + "000000")[:6]))


def display(value):
    if value is None:
        return "null"
    if value is True or value is False:
        return str(value).lower()
    if isinstance(value, str):
        return value
    sign, value = ("-", -value) if value < 0 else ("", value)
    whole, frac = divmod(value, SCALE)
    return f"{sign}{whole}" + (f".{frac:06}".rstrip("0") if frac else "")


def load(text):
    lines = text.splitlines()
    _, _, minutes, guard = lines[0].split()
    cut = lines.index("OUTPUTS")
    nodes, history = [], {}

    def keep(i, lag):
        if lag:
            history[i] = max(history.get(i, 0), lag)

    for line in lines[1:cut]:
        op, *a = line.split()
        if op == "NUM":
            nodes.append(("CONST", int(a[0])))
        elif op == "TEXT":
            nodes.append(("CONST", bytes.fromhex(a[0][1:]).decode()))
        elif op == "FLAG":
            nodes.append(("CONST", a[0] == "true"))
        elif op == "FIELD":
            nodes.append(("FIELD", a[0]))
        else:
            args = tuple(map(int, a))
            if op == "LAG":
                keep(*args)
            elif op.startswith("CROSSES"):
                keep(args[0], 1)
                keep(args[1], 1)
            nodes.append((op, *args))
    outputs = []
    for line in lines[cut + 1:]:
        op, *a = line.split()
        if op in ("SIGNAL", "PLOT"):
            outputs.append((op, bytes.fromhex(a[0][1:]).decode(), int(a[1])))
        else:
            outputs.append((op, *map(int, a)))
    return int(guard) or None, nodes, outputs, history


class Rolling:
    def __init__(self, size):
        self.size, self.items, self.sum, self.missing = size, deque(), 0, 0

    def push(self, value, op):
        items = self.items
        if len(items) == self.size:
            old = items.popleft()
            if old is None:
                self.missing -= 1
            else:
                self.sum -= old
        items.append(value)
        if value is None:
            self.missing += 1
        else:
            self.sum += value
        if len(items) < self.size or self.missing:
            return None
        if op == "SMA":
            return rounded(self.sum, self.size)
        return max(items) if op == "HIGHEST" else min(items)


class Engine:
    def __init__(self, module):
        self.stop, self.nodes, self.outputs, self.keep = module
        self.history = {i: deque(maxlen=n) for i, n in self.keep.items()}
        self.windows = {i: Rolling(n[2]) for i, n in enumerate(self.nodes)
                        if n[0] in ("SMA", "HIGHEST", "LOWEST")}
        self.state = [i for i, n in enumerate(self.nodes)
                      if i in self.windows or n[0].startswith("CROSSES")]
        self.shares, self.entry, self.pending = 0, None, None

    def prior(self, i, lag):
        past = self.history.get(i, ())
        return past[lag - 1] if len(past) >= lag else None

    def pct(self, bar):
        close = bar.get("close")
        if not self.entry or close is None:
            return None
        return rounded((close - self.entry) * SCALE, self.entry)

    def eval(self, i):
        if i in self.cache:
            return self.cache[i]
        node = self.nodes[i]
        op = node[0]
        if op == "CONST":
            value = node[1]
        elif op == "FIELD":
            value = self.field(node[1])
        elif op == "LAG":
            value = self.prior(node[1], node[2]) if node[2] else self.eval(node[1])
        elif i in self.windows:
            value = self.windows[i].push(self.eval(node[1]), op)
        elif op == "NEG":
            value = self.eval(node[1])
            value = None if value is None else -value
        elif op == "NOT":
            value = self.eval(node[1])
            value = None if value is None else not value
        elif op.startswith("CROSSES"):
            a, b = self.eval(node[1]), self.eval(node[2])
            x, y = self.prior(node[1], 1), self.prior(node[2], 1)
            if None in (a, b, x, y):
                value = None
            else:
                value = x <= y and a > b if op == "CROSSES_ABOVE" else x >= y and a < b
        else:
            value = self.binary(op, node[1], node[2])
        self.cache[i] = value
        return value

    def binary(self, op, left, right):
        a = self.eval(left)
        if op == "AND" and a is False:
            return False
        if op == "OR" and a is True:
            return True
        b = self.eval(right)
        if op == "AND":
            return False if b is False else None if a is None or b is None else True
        if op == "OR":
            return True if b is True else None if a is None or b is None else False
        if a is None or b is None:
            return None
        if op == "ADD": return a + b
        if op == "SUB": return a - b
        if op == "MUL": return rounded(a * b, SCALE)
        if op == "DIV": return rounded(a * SCALE, b)
        if op == "GT": return a > b
        if op == "GE": return a >= b
        if op == "LT": return a < b
        if op == "LE": return a <= b
        return (a == b) == (op == "EQ")

    def field(self, name):
        bar = self.bar
        if name == "position.shares":
            return self.shares * SCALE
        if name == "position.avg_entry_price":
            return self.entry
        if name == "position.return_pct":
            return self.pct(bar)
        if name == "change_from_prev_close_pct":
            close, prev = bar.get("close"), bar.get("prev_day_close")
            return rounded((close - prev) * SCALE, prev) if prev and close is not None else None
        return bar.get(name)

    def fill(self, price, events):
        order, self.pending = self.pending, None
        if order is None or price is None:
            return
        buy, shares = order
        if buy and not self.shares:
            self.entry, self.shares = price, shares
            events.append(f"fill\tbuy\t{shares}\t{display(price)}")
        elif not buy and self.shares:
            shares = min(shares, self.shares)
            pnl = (price - self.entry) * shares
            self.shares -= shares
            if not self.shares:
                self.entry = None
            events.append(f"fill\tsell\t{shares}\t{display(price)}\t{display(pnl)}")

    def queue(self, buy, shares, reason, events):
        if self.pending or buy == (self.shares > 0):
            return
        shares = shares if buy else min(shares, self.shares)
        self.pending = buy, shares
        events.append(f"intent\t{'buy' if buy else 'sell'}\t{shares}\t{reason}")

    def step(self, bar):
        self.bar, self.cache, events = bar, {}, []
        self.fill(bar.get("open"), events)
        for i in self.state:
            self.eval(i)
        pct = self.pct(bar)
        stop = self.stop is not None and pct is not None and pct <= -self.stop
        if stop:
            self.queue(False, self.shares, "stop_loss", events)
        for op, a, *b in self.outputs:
            if op == "EVAL":
                self.eval(a)
            elif op == "SIGNAL":
                if self.eval(b[0]) is True:
                    events.append(f"signal\t{a}")
            elif op == "PLOT":
                events.append(f"plot\t{a}\t{display(self.eval(b[0]))}")
            elif not stop and self.eval(a) is True:
                self.queue(op == "BUY", b[0], "strategy", events)
        for i, value in [(i, self.eval(i)) for i in self.history]:
            self.history[i].appendleft(value)
        return events


def main():
    engine = Engine(load(open(sys.argv[1], encoding="utf-8").read()))
    out = []
    with open(sys.argv[2], encoding="utf-8") as file:
        names = next(file).rstrip("\n").split("\t")
        for number, line in enumerate(file, 1):
            bar = {}
            for name, cell in zip(names, line.rstrip("\n").split("\t")):
                bar[name] = (None if cell == "" else cell if name in TEXT
                             else int(cell) if name in TIME else fixed(cell))
            time = bar["bar_close_time"]
            for event in engine.step(bar):
                out.append(f"{number}\t{time}\t{event}\n")
    sys.stdout.write("".join(out))


if __name__ == "__main__":
    main()

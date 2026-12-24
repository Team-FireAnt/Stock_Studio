//! 성능 비교용 러스트 VM. c/vm.c와 같은 설계(이름 대신 번호로 값을 찾음)로 만들었다.
use std::io::{BufRead, BufReader, Write};

const SCALE: i128 = 1_000_000;

#[derive(Clone, Copy, PartialEq)]
enum V {
    None,
    Num(i64),
    Bool(bool),
    Text(usize),
}
use V::{Bool, Num, Text};

const FIELDS: [&str; 22] = [
    "open", "high", "low", "close", "prev_day_close", "reference_price", "day_open", "day_high", "day_low",
    "volume", "day_volume", "traded_value", "day_traded_value", "stock.ticker", "stock.exchange", "market.name",
    "bar_open_time", "bar_close_time", "change_from_prev_close_pct", "position.shares", "position.return_pct",
    "position.avg_entry_price",
];
const CLOSE: usize = 3;
const PREV: usize = 4;
const TIME: usize = 17;

#[derive(Clone, Copy, PartialEq)]
enum Op { Add, Sub, Mul, Div, Eq, Ne, Lt, Le, Gt, Ge }

#[derive(Clone, Copy)]
enum Node {
    Const(V),
    Field(usize),
    Neg(usize),
    Not(usize),
    Lag(usize, usize),
    Window(u8, usize),
    Cross(bool, usize, usize),
    Logic(bool, usize, usize),
    Binary(Op, usize, usize),
}

enum Output {
    Eval(usize),
    Signal(String, usize),
    Plot(String, usize),
    Order(usize, i64),
}

fn fail(message: &str) -> ! {
    eprintln!("{message}");
    std::process::exit(1);
}

#[inline]
fn rounded(n: i128, d: i128) -> i64 {
    if d == 0 {
        fail("E_ZERO");
    }
    let negative = (n < 0) != (d < 0);
    let (n, d) = (n.abs(), d.abs());
    let (mut q, r) = match (i64::try_from(n), i64::try_from(d)) {
        (Ok(n), Ok(d)) => (i128::from(n / d), i128::from(n % d)),
        _ => (n / d, n % d),
    };
    if r * 2 > d || (r * 2 == d && q & 1 == 1) {
        q += 1;
    }
    i64::try_from(if negative { -q } else { q }).unwrap_or_else(|_| fail("E_RANGE"))
}

#[derive(Default)]
struct Ring {
    items: Vec<V>,
    len: usize,
    head: usize,
    missing: usize,
    sum: i128,
}

impl Ring {
    fn new(size: usize) -> Self {
        Self { items: vec![V::None; size], ..Self::default() }
    }

    #[inline]
    fn remember(&mut self, v: V) {
        self.items[self.head] = v;
        self.head += 1;
        if self.head == self.items.len() {
            self.head = 0;
        }
        if self.len < self.items.len() {
            self.len += 1;
        }
    }

    #[inline]
    fn prior(&self, lag: usize) -> V {
        if self.len < lag {
            return V::None;
        }
        let k = if self.head >= lag { self.head - lag } else { self.head + self.items.len() - lag };
        self.items[k]
    }

    #[inline]
    fn roll(&mut self, v: V, op: u8) -> V {
        if self.len == self.items.len() {
            match self.items[self.head] {
                Num(old) => self.sum -= i128::from(old),
                _ => self.missing -= 1,
            }
        }
        match v {
            Num(x) => self.sum += i128::from(x),
            _ => self.missing += 1,
        }
        self.remember(v);
        if self.len < self.items.len() || self.missing > 0 {
            return V::None;
        }
        if op == 0 {
            return Num(rounded(self.sum, self.items.len() as i128));
        }
        let numbers = self.items.iter().map(|v| if let Num(x) = v { *x } else { 0 });
        Num(if op == 1 { numbers.max() } else { numbers.min() }.unwrap())
    }
}

#[derive(Default)]
struct Engine {
    nodes: Vec<Node>,
    outputs: Vec<Output>,
    history: Vec<Ring>,
    windows: Vec<Ring>,
    state: Vec<usize>,
    stop: i64,
    bar: Vec<V>,
    cache: Vec<V>,
    stamp: Vec<u32>,
    now: u32,
    texts: Vec<String>,
    held: i64,
    entry: i64,
    pending: i64,
}

impl Engine {
    fn intern(&mut self, text: &str) -> usize {
        self.texts.iter().position(|t| t == text).unwrap_or_else(|| {
            self.texts.push(text.into());
            self.texts.len() - 1
        })
    }

    fn load(text: &str) -> Self {
        let mut e = Self { bar: vec![V::None; FIELDS.len()], ..Self::default() };
        let (head, rest) = text.split_once('\n').unwrap_or_else(|| fail("모듈 형식 오류"));
        e.stop = head.split(' ').nth(3).and_then(|s| s.parse().ok()).unwrap_or_else(|| fail("모듈 형식 오류"));
        let (nodes, outputs) = rest.split_once("OUTPUTS\n").unwrap_or_else(|| fail("모듈 형식 오류"));
        let int = |s: &str| s.parse::<usize>().unwrap_or_else(|_| fail("피연산자 오류"));
        let unhex = |s: &str| {
            let bytes = (1..s.len()).step_by(2).map(|i| u8::from_str_radix(&s[i..i + 2], 16).unwrap()).collect();
            String::from_utf8(bytes).unwrap()
        };
        let mut keep = vec![0; nodes.lines().count()];
        for (i, line) in nodes.lines().enumerate() {
            let f: Vec<&str> = line.split(' ').collect();
            let mut window = Ring::default();
            let node = match f[0] {
                "NUM" => Node::Const(Num(f[1].parse().unwrap())),
                "FLAG" => Node::Const(Bool(f[1] == "true")),
                "TEXT" => Node::Const(Text(e.intern(&unhex(f[1])))),
                "FIELD" => Node::Field(FIELDS.iter().position(|n| *n == f[1]).unwrap_or_else(|| fail("알 수 없는 필드"))),
                "NEG" => Node::Neg(int(f[1])),
                "NOT" => Node::Not(int(f[1])),
                "LAG" => {
                    keep[int(f[1])] = keep[int(f[1])].max(int(f[2]));
                    Node::Lag(int(f[1]), int(f[2]))
                }
                "SMA" | "HIGHEST" | "LOWEST" => {
                    window = Ring::new(int(f[2]));
                    e.state.push(i);
                    Node::Window(match f[0] { "SMA" => 0, "HIGHEST" => 1, _ => 2 }, int(f[1]))
                }
                "CROSSES_ABOVE" | "CROSSES_BELOW" => {
                    for k in [int(f[1]), int(f[2])] {
                        keep[k] = keep[k].max(1);
                    }
                    e.state.push(i);
                    Node::Cross(f[0] == "CROSSES_ABOVE", int(f[1]), int(f[2]))
                }
                "AND" | "OR" => Node::Logic(f[0] == "OR", int(f[1]), int(f[2])),
                op => {
                    let op = match op {
                        "ADD" => Op::Add, "SUB" => Op::Sub, "MUL" => Op::Mul, "DIV" => Op::Div, "EQ" => Op::Eq,
                        "NE" => Op::Ne, "LT" => Op::Lt, "LE" => Op::Le, "GT" => Op::Gt, "GE" => Op::Ge,
                        _ => fail("알 수 없는 명령"),
                    };
                    Node::Binary(op, int(f[1]), int(f[2]))
                }
            };
            e.nodes.push(node);
            e.windows.push(window);
        }
        for line in outputs.lines() {
            let f: Vec<&str> = line.split(' ').collect();
            e.outputs.push(match f[0] {
                "EVAL" => Output::Eval(int(f[1])),
                "SIGNAL" => Output::Signal(unhex(f[1]), int(f[2])),
                "PLOT" => Output::Plot(unhex(f[1]), int(f[2])),
                side => Output::Order(int(f[1]), int(f[2]) as i64 * if side == "BUY" { 1 } else { -1 }),
            });
        }
        e.history = keep.into_iter().map(Ring::new).collect();
        e.cache = vec![V::None; e.nodes.len()];
        e.stamp = vec![0; e.nodes.len()];
        e
    }

    fn profit(&self) -> V {
        match self.bar[CLOSE] {
            Num(close) if self.held > 0 && self.entry > 0 => {
                Num(rounded((i128::from(close) - i128::from(self.entry)) * SCALE, self.entry.into()))
            }
            _ => V::None,
        }
    }

    #[inline]
    fn field(&self, f: usize) -> V {
        match f {
            18 => match (self.bar[CLOSE], self.bar[PREV]) {
                (Num(close), Num(prev)) if prev > 0 => {
                    Num(rounded((i128::from(close) - i128::from(prev)) * SCALE, prev.into()))
                }
                _ => V::None,
            },
            19 => Num(self.held * SCALE as i64),
            20 => self.profit(),
            21 if self.held > 0 => Num(self.entry),
            21 => V::None,
            _ => self.bar[f],
        }
    }

    fn eval(&mut self, i: usize) -> V {
        if self.stamp[i] == self.now {
            return self.cache[i];
        }
        let v = match self.nodes[i] {
            Node::Const(v) => v,
            Node::Field(f) => self.field(f),
            Node::Neg(a) => match self.eval(a) {
                Num(x) => Num(rounded(-i128::from(x), 1)),
                v => v,
            },
            Node::Not(a) => match self.eval(a) {
                Bool(x) => Bool(!x),
                v => v,
            },
            Node::Lag(a, 0) => self.eval(a),
            Node::Lag(a, lag) => self.history[a].prior(lag),
            Node::Window(op, a) => {
                let v = self.eval(a);
                self.windows[i].roll(v, op)
            }
            Node::Cross(up, a, b) => {
                let (x, y) = (self.eval(a), self.eval(b));
                match (self.history[a].prior(1), self.history[b].prior(1), x, y) {
                    (Num(p), Num(q), Num(x), Num(y)) => Bool(if up { p <= q && x > y } else { p >= q && x < y }),
                    _ => V::None,
                }
            }
            Node::Logic(or, a, b) => {
                let x = self.eval(a);
                if x == Bool(or) {
                    x
                } else {
                    let y = self.eval(b);
                    if y == Bool(or) { y } else if x == V::None || y == V::None { V::None } else { Bool(!or) }
                }
            }
            Node::Binary(op, a, b) => {
                let (x, y) = (self.eval(a), self.eval(b));
                match (x, y) {
                    (V::None, _) | (_, V::None) => V::None,
                    (Num(p), Num(q)) => {
                        let (m, n) = (i128::from(p), i128::from(q));
                        match op {
                            Op::Add => Num(rounded(m + n, 1)),
                            Op::Sub => Num(rounded(m - n, 1)),
                            Op::Mul => Num(rounded(m * n, SCALE)),
                            Op::Div => Num(rounded(m * SCALE, n)),
                            Op::Eq => Bool(p == q),
                            Op::Ne => Bool(p != q),
                            Op::Lt => Bool(p < q),
                            Op::Le => Bool(p <= q),
                            Op::Gt => Bool(p > q),
                            Op::Ge => Bool(p >= q),
                        }
                    }
                    _ => Bool((x == y) == (op == Op::Eq)),
                }
            }
        };
        self.stamp[i] = self.now;
        self.cache[i] = v;
        v
    }

    fn show(&self, v: V) -> String {
        match v {
            V::None => "null".into(),
            Bool(b) => b.to_string(),
            Text(t) => self.texts[t].clone(),
            Num(x) => {
                let m = i128::from(x).abs();
                let sign = if x < 0 { "-" } else { "" };
                if m % SCALE == 0 {
                    return format!("{sign}{}", m / SCALE);
                }
                format!("{sign}{}.{:06}", m / SCALE, m % SCALE).trim_end_matches('0').into()
            }
        }
    }

    fn queue(&mut self, shares: i64, why: &str, out: &mut impl Write, row: usize, time: i64) {
        if self.pending != 0 || (shares > 0) == (self.held > 0) {
            return;
        }
        self.pending = if shares > 0 { shares } else { shares.max(-self.held) };
        let side = if shares > 0 { "buy" } else { "sell" };
        let _ = writeln!(out, "{row}\t{time}\tintent\t{side}\t{}\t{why}", self.pending.abs());
    }

    fn step(&mut self, row: usize, time: i64, out: &mut impl Write) {
        self.now += 1;
        let order = std::mem::take(&mut self.pending);
        if let (true, Num(price)) = (order != 0, self.bar[0]) {
            if order > 0 && self.held == 0 {
                (self.entry, self.held) = (price, order);
                let _ = writeln!(out, "{row}\t{time}\tfill\tbuy\t{order}\t{}", self.show(Num(price)));
            } else if order < 0 && self.held > 0 {
                let n = (-order).min(self.held);
                let pnl = rounded((i128::from(price) - i128::from(self.entry)) * i128::from(n), 1);
                self.held -= n;
                let _ = writeln!(out, "{row}\t{time}\tfill\tsell\t{n}\t{}\t{}", self.show(Num(price)), self.show(Num(pnl)));
            }
        }
        for k in 0..self.state.len() {
            self.eval(self.state[k]);
        }
        let stop = self.stop > 0 && matches!(self.profit(), Num(p) if p <= -self.stop);
        if stop {
            self.queue(-self.held, "stop_loss", out, row, time);
        }
        let outputs = std::mem::take(&mut self.outputs);
        for output in &outputs {
            match output {
                Output::Eval(i) => { self.eval(*i); }
                Output::Signal(name, i) => {
                    if self.eval(*i) == Bool(true) {
                        let _ = writeln!(out, "{row}\t{time}\tsignal\t{name}");
                    }
                }
                Output::Plot(name, i) => {
                    let v = self.eval(*i);
                    let _ = writeln!(out, "{row}\t{time}\tplot\t{name}\t{}", self.show(v));
                }
                Output::Order(i, shares) => {
                    if !stop && self.eval(*i) == Bool(true) {
                        self.queue(*shares, "strategy", out, row, time);
                    }
                }
            }
        }
        self.outputs = outputs;
        for i in 0..self.nodes.len() {
            if !self.history[i].items.is_empty() {
                self.eval(i);
            }
        }
        for i in 0..self.nodes.len() {
            if !self.history[i].items.is_empty() {
                let v = self.cache[i];
                self.history[i].remember(v);
            }
        }
    }
}

fn fixed(s: &str) -> i64 {
    let (negative, s) = s.strip_prefix('-').map_or((false, s), |s| (true, s));
    let (mut v, mut digits, mut after) = (0_i64, 0, false);
    for b in s.bytes() {
        if b == b'.' {
            after = true;
        } else if digits < 6 {
            v = v * 10 + i64::from(b - b'0');
            digits += i32::from(after);
        }
    }
    v *= 10_i64.pow(6 - digits as u32);
    if negative { -v } else { v }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let mut engine = Engine::load(&std::fs::read_to_string(&args[1]).unwrap());
    let mut reader = BufReader::with_capacity(1 << 16, std::fs::File::open(&args[2]).unwrap());
    let mut line = String::new();
    reader.read_line(&mut line).unwrap();
    let columns: Vec<_> = line.trim_end().split('\t').map(|c| FIELDS.iter().position(|f| *f == c)).collect();
    let mut out = std::io::stdout().lock();
    let mut row = 0;
    loop {
        line.clear();
        if reader.read_line(&mut line).unwrap() == 0 {
            return;
        }
        for (cell, column) in line.trim_end_matches(['\r', '\n']).split('\t').zip(&columns) {
            let Some(k) = *column else { continue };
            engine.bar[k] = match k {
                _ if cell.is_empty() => V::None,
                13..=15 => Text(engine.intern(cell)),
                16 | 17 => Num(cell.parse().unwrap()),
                _ => Num(fixed(cell)),
            };
        }
        row += 1;
        let Num(time) = engine.bar[TIME] else { fail("마감 시각이 필요합니다.") };
        engine.step(row, time, &mut out);
    }
}

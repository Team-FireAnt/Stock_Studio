//! 어떤 글자가 들어와도 멈추지 않고 진단을 낸다(명세 13.11의 S-06). 서버와 브라우저가 사용자가 쓴 글을 그대로 넣기 때문이다.

use alchemy_compiler::{check, compile, Diagnostic};
use alchemy_module::json::Json;
use alchemy_module::Module;

const SOURCE: &str = "trade
leader = \"990010\"
guard { stop_loss = 3% }
on candle(1m) {
    avg = sma(close[1], 20) // previous bars
    busy = volume > sma(volume, 5) * 1.5
    crossed = cross_up(close, avg) and not (busy or false)
    signal notice = crossed
    draw(avg, \"#AABBCC\")
    mark(crossed, \"B\\\"uy\", \"red\", \"star\", low - 10원)
    panel(\"RSI\") {
        draw(rsi(close, 14))
        line(-70)
    }
    if crossed and has(leader.suppliers, stock) { buy(10주, close, 5m) }
    if within(stock.vi.started, 10m) { sell(my.shares / 2) }
}
";

const PIECES: [&str; 34] = [
    "(",
    ")",
    "[",
    "]",
    "{",
    "}",
    "\"",
    "\\",
    "//",
    "\n",
    "\r",
    "\t",
    "\0",
    "\u{feff}",
    "\u{200b}",
    "평",
    "\u{1111}",
    "🙂",
    "%",
    "m",
    "주",
    "만",
    "999999999999999999999",
    "0.0000001",
    "-",
    "not",
    "and",
    "if",
    "else",
    "on",
    "panel",
    "close",
    ".",
    "=",
];

/// 돌릴 때마다 같은 수를 내는 간단한 난수.
struct Random(u64);

impl Random {
    fn below(&mut self, limit: usize) -> usize {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        (self.0 % limit as u64) as usize
    }
}

fn boundaries(text: &str) -> Vec<usize> {
    text.char_indices()
        .map(|(place, _)| place)
        .chain([text.len()])
        .collect()
}

/// 진단이 소스 안의 자리를 가리키고 JSON으로도 적히는지 본다.
fn assert_explained(source: &str, error: &Diagnostic) {
    let source = source.strip_prefix('\u{feff}').unwrap_or(source);
    let source = source.replace("\r\n", "\n").replace('\r', "\n");
    let lines = source.split('\n').collect::<Vec<_>>();
    for position in [error.span.start, error.span.end] {
        let line = lines.get(position.line - 1);
        let width = line.map_or(0, |line| line.chars().count());
        assert!(
            line.is_some() && (1..=width + 2).contains(&position.column),
            "{error:?}\n{source}"
        );
    }
    let (start, end) = (error.span.start, error.span.end);
    assert!((start.line, start.column) <= (end.line, end.column));
    assert!(error.code.starts_with("E_") && !error.message.is_empty());
}

fn try_source(source: &str) {
    match compile(source) {
        Ok(compiled) => {
            // 통과한 것은 저장했다가 다시 읽어도 같다.
            let text = compiled.module.to_text();
            assert_eq!(Module::load(&text).unwrap().to_text(), text);
        }
        Err(error) => assert_explained(source, &error),
    }
}

#[test]
fn a_source_cut_anywhere_is_explained() {
    compile(SOURCE).unwrap();
    for end in boundaries(SOURCE) {
        try_source(&SOURCE[..end]);
        try_source(&SOURCE[end..]);
    }
}

#[test]
fn a_source_with_random_changes_is_explained() {
    let mut random = Random(20_261_231);
    for _ in 0..20_000 {
        let mut source = SOURCE.to_owned();
        for _ in 0..=random.below(4) {
            let places = boundaries(&source);
            let start = places[random.below(places.len())];
            let end = places[random.below(places.len())];
            let piece = PIECES[random.below(PIECES.len())];
            match random.below(3) {
                0 => source.insert_str(start, piece),
                1 if start <= end && end - start < 40 => source.replace_range(start..end, piece),
                _ => {
                    let next = places.iter().find(|place| **place > start);
                    source.replace_range(start..*next.unwrap_or(&start), "");
                }
            }
        }
        try_source(&source);
    }
}

#[test]
fn deep_and_long_sources_are_refused_without_crashing() {
    let wrap = |open: &str, middle: &str, close: &str, depth: usize| {
        let line = format!("x = {}{middle}{}", open.repeat(depth), close.repeat(depth));
        format!("on candle(1m) {{\n    {line}\n}}\n")
    };
    for (open, middle, close) in [
        ("(", "close", ")"),
        ("-", "close", ""),
        ("not ", "true", ""),
        ("sma(", "close", ", 2)"),
        ("(close + ", "close", ")"),
        ("close", "", "[1]"),
        ("close + ", "close", ""),
        ("true and ", "true", ""),
    ] {
        try_source(&wrap(open, middle, close, 200));
        for depth in [1_000, 100_000] {
            try_source(&wrap(open, middle, close, depth));
        }
    }
    let deep = compile(&wrap("(", "close", ")", 100_000)).unwrap_err();
    assert_eq!(deep.code, "E_DEPTH");

    let panels = format!("on candle(1m) {{\n{}", "panel(\"가\") {\n".repeat(50_000));
    try_source(&panels);
    let ifs = format!("on candle(1m) {{\n{}", "if true {\n".repeat(50_000));
    try_source(&ifs);
    try_source(&"가".repeat(300_000));
    try_source(&"\n".repeat(300_000));
    try_source(&format!(
        "on candle(1m) {{\n    x = \"{}\"\n}}",
        "가".repeat(300_000)
    ));
    try_source(&format!(
        "on candle(1m) {{\n    x = {}\n}}",
        "9".repeat(300_000)
    ));
}

#[test]
fn a_variable_used_many_times_does_not_blow_up() {
    // 변수를 풀어 쓰면 줄마다 두 배로 길어진다. 계산과 카드 글자가 함께 커지면 안 된다.
    let mut lines = String::from("    v0 = close > open\n");
    for index in 1..200 {
        let before = index - 1;
        lines.push_str(&format!(
            "    v{index} = v{before} and v{before} or v{before}\n"
        ));
    }
    let source = format!(
        "guard {{ stop_loss = 3% }}\non candle(1m) {{\n{lines}    if v199 {{ buy(1주) }}\n}}\n"
    );
    let text = check(&source);
    assert!(text.len() < 1_000_000, "{}", text.len());
    assert!(Json::parse(&text).is_ok());
}

#[test]
fn a_saved_module_with_random_changes_is_refused_or_read() {
    let text = compile(SOURCE).unwrap().module.to_text();
    let lines = text.lines().collect::<Vec<_>>();
    let mut random = Random(7);
    let words = [
        "0",
        "-1",
        "3",
        "65536",
        "99999999999999999999",
        "x",
        "xff",
        "SMA",
        "LAG",
        "BUY",
        "WON",
    ];
    for _ in 0..20_000 {
        let mut changed = lines.clone();
        let place = random.below(changed.len());
        let edited;
        match random.below(4) {
            0 => {
                changed.remove(place);
            }
            1 => changed.swap(place, random.below(lines.len())),
            2 => changed.insert(place, lines[random.below(lines.len())]),
            _ => {
                let mut parts = changed[place].split(' ').collect::<Vec<_>>();
                let part = random.below(parts.len());
                parts[part] = words[random.below(words.len())];
                edited = parts.join(" ");
                changed[place] = &edited;
            }
        }
        let changed = changed.join("\n");
        if let Ok(module) = Module::load(&changed) {
            // 읽었으면 뜻이 정해진 모듈이다.
            assert!(Module::load(&module.to_text()).is_ok(), "{changed}");
        }
    }
}

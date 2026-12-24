//! 성능 비교용 러스트 컴파일러. alchemy/compiler의 파이썬 코드를 그대로 옮겼다.
//! 다른 점: 변수 이름의 NFC 정규화는 하지 않는다(러스트 표준 라이브러리에 없음).
use std::collections::{HashMap, HashSet};

const SCALE: i128 = 1_000_000;
type Result<T> = std::result::Result<T, String>;

#[derive(Clone, Debug)]
struct Token {
    kind: &'static str,
    text: String,
    line: usize,
    column: usize,
}

fn fail<T>(token: &Token, code: &str, message: &str) -> Result<T> {
    Err(format!("{}:{} {code} {message}", token.line, token.column))
}

// ---------------------------------------------------------------- 렉서
const KEYWORDS: [&str; 9] = ["on", "signal", "and", "or", "not", "true", "false", "if", "guard"];
const SYMBOLS: [&str; 18] = [
    "(", ")", "[", "]", "{", "}", ".", ",", "=", "+", "-", "*", "/", "<", ">", "==", "!=", ">=",
];

struct Lexer {
    source: Vec<char>,
    offset: usize,
    line: usize,
    column: usize,
    open: Vec<Token>,
}

fn word(c: char) -> bool {
    c.is_alphanumeric() || c == '_'
}

fn partner(kind: &str) -> &'static str {
    match kind {
        "(" => ")",
        "[" => "]",
        _ => "}",
    }
}

impl Lexer {
    fn at(&self, i: usize) -> Option<char> {
        self.source.get(i).copied()
    }

    fn starts(&self, i: usize, text: &str) -> bool {
        text.chars().enumerate().all(|(k, c)| self.at(i + k) == Some(c))
    }

    fn number_end(&self) -> usize {
        let digit = |i: usize| self.at(i).is_some_and(|c| c.is_ascii_digit());
        let mut end = self.offset + 1;
        if self.at(self.offset) != Some('0') {
            while digit(end) {
                end += 1;
            }
        }
        if self.at(end) == Some('.') && digit(end + 1) {
            end += 2;
            while digit(end) {
                end += 1;
            }
        }
        for unit in ["KRW", "shares", "%", "m"] {
            if self.starts(end, unit) {
                return end + unit.len();
            }
        }
        for scale in ["천만", "천", "만", "억"] {
            if self.starts(end, scale) {
                end += scale.chars().count();
                break;
            }
        }
        if matches!(self.at(end), Some('원' | '주')) {
            end += 1;
        }
        end
    }

    fn string_end(&self) -> Option<usize> {
        let mut i = self.offset + 1;
        loop {
            match self.at(i)? {
                '"' => return Some(i + 1),
                '\\' if matches!(self.at(i + 1), Some('"' | '\\')) => i += 2,
                '\\' | '\r' | '\n' => return None,
                _ => i += 1,
            }
        }
    }

    fn next(&mut self) -> Result<Token> {
        while let Some(c) = self.at(self.offset) {
            let mut token = Token { kind: "", text: c.to_string(), line: self.line, column: self.column };
            if c == ' ' || c == '\t' {
                self.column += 1;
                self.offset += 1;
                continue;
            }
            if self.starts(self.offset, "//") {
                while self.at(self.offset).is_some_and(|c| c != '\n') {
                    self.offset += 1;
                }
                continue;
            }
            if c == '\n' {
                self.line += 1;
                self.column = 1;
                self.offset += 1;
                if self.open.iter().any(|t| t.kind != "{") {
                    continue;
                }
                token.kind = "NL";
                return Ok(token);
            }
            let end;
            if c == '"' {
                let Some(found) = self.string_end() else {
                    return fail(&token, "E_LITERAL", "문자열 또는 이스케이프가 올바르지 않습니다.");
                };
                end = found;
                token.kind = "string";
            } else if c.is_ascii_digit() {
                end = self.number_end();
                if self.at(end).is_some_and(|c| word(c) || c == '.' || c == '%') {
                    return fail(&token, "E_LITERAL", "숫자 또는 단위 표기가 올바르지 않습니다.");
                }
                token.kind = "number";
            } else if c.is_alphabetic() || c == '_' {
                let mut i = self.offset + 1;
                while self.at(i).is_some_and(word) {
                    i += 1;
                }
                end = i;
                let name: String = self.source[self.offset..end].iter().collect();
                token.kind = KEYWORDS.iter().find(|k| **k == name).copied().unwrap_or("name");
            } else {
                let pair: String = self.source[self.offset..(self.offset + 2).min(self.source.len())]
                    .iter()
                    .collect();
                let text = if [">=", "<=", "==", "!="].contains(&pair.as_str()) { pair } else { c.to_string() };
                token.kind = match SYMBOLS.iter().find(|s| **s == text) {
                    Some(symbol) => symbol,
                    None if text == "<=" => "<=",
                    None => return fail(&token, "E_LEX", &format!("알 수 없는 문자 {c:?}")),
                };
                end = self.offset + token.kind.len();
            }
            token.text = self.source[self.offset..end].iter().collect();
            if matches!(token.kind, "(" | "[" | "{") {
                self.open.push(token.clone());
            }
            if matches!(token.kind, ")" | "]" | "}") {
                match self.open.last() {
                    Some(open) if partner(open.kind) == token.kind => {
                        self.open.pop();
                    }
                    open => {
                        let expected = open.map_or("없음", |t| partner(t.kind));
                        return fail(&token, "E_DELIMITER", &format!("기대하는 닫는 기호: {expected}"));
                    }
                }
            }
            self.column += end - self.offset;
            self.offset = end;
            return Ok(token);
        }
        if let Some(open) = self.open.last() {
            return fail(open, "E_DELIMITER", &format!("{}가 필요합니다.", partner(open.kind)));
        }
        Ok(Token { kind: "EOF", text: String::new(), line: self.line, column: self.column })
    }
}

// ---------------------------------------------------------------- 파서
struct Expr {
    op: &'static str,
    token: Token,
    args: Vec<Expr>,
    name: String,
}

enum Statement {
    If(Token, Expr, Vec<Statement>),
    Call(Token, Expr),
    Bind(Token, Expr),
    Signal(Token, Expr),
}

struct Parser {
    lexer: Lexer,
    current: Token,
}

fn priority(kind: &str) -> u8 {
    match kind {
        "or" => 1,
        "and" => 2,
        "==" | "!=" | "<" | ">" | "<=" | ">=" => 4,
        "+" | "-" => 5,
        "*" | "/" => 6,
        _ => 0,
    }
}

fn expr(op: &'static str, token: Token, args: Vec<Expr>) -> Expr {
    Expr { op, token, args, name: String::new() }
}

impl Parser {
    fn new(source: &str) -> Result<Self> {
        let source = source.replace("\r\n", "\n").chars().collect();
        let mut lexer = Lexer { source, offset: 0, line: 1, column: 1, open: Vec::new() };
        let current = lexer.next()?;
        Ok(Self { lexer, current })
    }

    fn advance(&mut self) -> Result<Token> {
        if self.current.kind == "EOF" {
            return Ok(self.current.clone());
        }
        let next = self.lexer.next()?;
        Ok(std::mem::replace(&mut self.current, next))
    }

    fn take(&mut self, kind: &str) -> Result<Token> {
        if self.current.kind != kind {
            let text = &self.current.text;
            return fail(&self.current, "E_SYNTAX", &format!("'{kind}' 필요. 입력: {text:?}"));
        }
        self.advance()
    }

    fn accept(&mut self, kind: &str) -> Result<Option<Token>> {
        if self.current.kind == kind { self.advance().map(Some) } else { Ok(None) }
    }

    fn lines(&mut self) -> Result<()> {
        while self.accept("NL")?.is_some() {}
        Ok(())
    }

    fn program(mut self) -> Result<(Token, Option<Expr>, Vec<Statement>)> {
        self.lines()?;
        let mut guard = None;
        if self.accept("guard")?.is_some() {
            self.take("{")?;
            self.lines()?;
            let name = self.take("name")?;
            if name.text != "stop_loss" {
                return fail(&name, "E_GUARD", "stop_loss 설정이 필요합니다.");
            }
            self.take("=")?;
            guard = Some(self.expression(1)?);
            self.lines()?;
            self.take("}")?;
            self.lines()?;
        }
        self.take("on")?;
        let handler = self.take("name")?;
        if handler.text != "bar_close" && handler.text != "candle" {
            return fail(&handler, "E_SYNTAX", "bar_close 또는 candle 핸들러가 필요합니다.");
        }
        self.take("(")?;
        let period = self.take("number")?;
        self.take(")")?;
        let statements = self.block()?;
        self.lines()?;
        self.take("EOF")?;
        Ok((period, guard, statements))
    }

    fn block(&mut self) -> Result<Vec<Statement>> {
        self.take("{")?;
        self.lines()?;
        let mut statements = Vec::new();
        while self.current.kind != "}" {
            statements.push(self.statement()?);
            if self.current.kind != "}" {
                self.take("NL")?;
                self.lines()?;
            }
        }
        self.take("}")?;
        Ok(statements)
    }

    fn statement(&mut self) -> Result<Statement> {
        if let Some(token) = self.accept("if")? {
            let condition = self.expression(1)?;
            return Ok(Statement::If(token, condition, self.block()?));
        }
        let signal = self.accept("signal")?.is_some();
        let name = self.take("name")?;
        if !signal && self.current.kind == "(" {
            let call = self.call(name.clone())?;
            return Ok(Statement::Call(name, call));
        }
        self.take("=")?;
        let value = self.expression(1)?;
        Ok(if signal { Statement::Signal(name, value) } else { Statement::Bind(name, value) })
    }

    fn call(&mut self, token: Token) -> Result<Expr> {
        self.take("(")?;
        let mut args = Vec::new();
        if self.current.kind != ")" {
            args.push(self.expression(1)?);
            while self.accept(",")?.is_some() {
                args.push(self.expression(1)?);
            }
        }
        self.take(")")?;
        Ok(expr("call", token, args))
    }

    fn expression(&mut self, minimum: u8) -> Result<Expr> {
        let token = self.advance()?;
        let mut left = match token.kind {
            "-" => {
                let value = self.expression(7)?;
                expr("neg", token, vec![value])
            }
            "not" if minimum > 3 => return fail(&token, "E_SYNTAX", "not 표현식을 괄호로 묶으세요."),
            "not" => {
                let value = self.expression(3)?;
                expr("not", token, vec![value])
            }
            _ => self.primary(token)?,
        };
        let mut compared = false;
        while priority(self.current.kind) >= minimum {
            let operator = self.advance()?;
            let level = priority(operator.kind);
            if level == 4 && compared {
                return fail(&operator, "E_SYNTAX", "비교를 and로 연결하세요.");
            }
            let right = self.expression(level + 1)?;
            left = expr(operator.kind, operator, vec![left, right]);
            compared = level == 4;
        }
        Ok(left)
    }

    fn primary(&mut self, token: Token) -> Result<Expr> {
        let mut node = match token.kind {
            "(" => {
                let node = self.expression(1)?;
                self.take(")")?;
                node
            }
            "number" | "string" | "true" | "false" => expr("literal", token, vec![]),
            "name" if self.current.kind == "(" => self.call(token)?,
            "name" => {
                let mut name = token.text.clone();
                while self.accept(".")?.is_some() {
                    name = name + "." + &self.take("name")?.text;
                }
                Expr { op: "name", token, args: vec![], name }
            }
            _ => return fail(&token, "E_SYNTAX", "수식이 필요합니다."),
        };
        while let Some(bracket) = self.accept("[")? {
            let offset = self.expression(1)?;
            self.take("]")?;
            node = expr("history", bracket, vec![node, offset]);
        }
        Ok(node)
    }
}

// ---------------------------------------------------------------- 검사와 코드 생성
#[derive(Clone, Copy)]
struct Value {
    index: usize,
    kind: &'static str,
    series: bool,
    fixed: Option<i128>,
}

fn field(name: &str) -> Option<&'static str> {
    Some(match name {
        "open" | "high" | "low" | "close" | "prev_day_close" | "reference_price" | "day_open"
        | "day_high" | "day_low" | "position.avg_entry_price" => "price",
        "volume" | "day_volume" | "position.shares" => "quantity",
        "traded_value" | "day_traded_value" => "money",
        "stock.ticker" | "stock.exchange" | "market.name" => "string",
        "bar_open_time" | "bar_close_time" => "timestamp",
        "change_from_prev_close_pct" | "position.return_pct" => "ratio",
        _ => return None,
    })
}

fn numeric(kind: &str) -> bool {
    matches!(kind, "number" | "ratio" | "price" | "money" | "quantity" | "krw")
}

fn window(name: &str) -> bool {
    matches!(name, "sma" | "highest" | "lowest")
}

fn reserved(name: &str) -> bool {
    field(name).is_some()
        || window(name)
        || matches!(
            name,
            "stock" | "market" | "position" | "bar_close" | "candle" | "stop_loss" | "plot"
                | "plot_marker" | "buy" | "sell" | "crosses_above" | "crosses_below"
        )
}

fn hex(text: &str) -> String {
    text.bytes().map(|b| format!("{b:02x}")).collect()
}

fn in_range(value: i128) -> bool {
    i64::try_from(value).is_ok()
}

fn half_even(numerator: i128, denominator: i128) -> i128 {
    let (q, r) = (numerator.div_euclid(denominator), numerator.rem_euclid(denominator));
    q + i128::from(r * 2 > denominator || (r * 2 == denominator && q % 2 != 0))
}

fn number(token: &Token) -> Result<(&'static str, i128)> {
    let split = token.text.find(|c: char| !c.is_ascii_digit() && c != '.').unwrap_or(token.text.len());
    let (raw, suffix) = token.text.split_at(split);
    if matches!(suffix, "m" | "shares") && raw.contains('.') {
        return fail(token, "E_LITERAL", "분과 주 수량은 정수여야 합니다.");
    }
    let (kind, multiplier, mut divisor) = match suffix {
        "" => ("number", 1, 1),
        "m" => ("duration", 1, 1),
        "shares" => ("quantity", 1, 1),
        "%" => ("ratio", 1, 100),
        "KRW" => ("krw", 1, 1),
        _ => {
            let kind = if suffix.ends_with('주') { "quantity" } else { "krw" };
            let multiplier = match suffix.trim_end_matches(['원', '주']) {
                "천" => 1_000,
                "만" => 10_000,
                "천만" => 10_000_000,
                "억" => 100_000_000,
                _ => 1,
            };
            (kind, multiplier, 1)
        }
    };
    let (whole, fraction) = raw.split_once('.').unwrap_or((raw, ""));
    let range = || fail(token, "E_LITERAL", "소수 6자리 또는 수치 범위를 초과했습니다.");
    if fraction.len() > 15 || whole.len() > 18 {
        return range();
    }
    divisor *= 10_i128.pow(fraction.len() as u32);
    let digits: i128 = format!("{whole}{fraction}").parse().map_err(|_| "숫자 오류".to_string())?;
    if suffix.ends_with('주') && digits * multiplier % divisor != 0 {
        return fail(token, "E_LITERAL", "주 수량은 정수여야 합니다.");
    }
    let scaled = digits * multiplier * SCALE;
    if scaled % divisor != 0 || !in_range(scaled / divisor) {
        return range();
    }
    Ok((kind, scaled / divisor))
}

fn integer(value: Value, token: &Token, minimum: i128, code: &str) -> Result<i128> {
    match value.fixed {
        Some(v) if value.kind == "number" && v % SCALE == 0 && (minimum..=65535).contains(&(v / SCALE)) => {
            Ok(v / SCALE)
        }
        _ => fail(token, code, &format!("{minimum}~65535 범위의 정수 상수가 필요합니다.")),
    }
}

fn binary_type(op: &str, a: &'static str, b: &'static str, token: &Token) -> Result<&'static str> {
    let (mut a, mut b) = (a, b);
    if a == "krw" && matches!(b, "price" | "money") {
        a = b;
    }
    if b == "krw" && matches!(a, "price" | "money") {
        b = a;
    }
    let sized = |t: &str| matches!(t, "price" | "money" | "quantity" | "krw");
    let found = match op {
        "and" | "or" if a == "bool" && b == "bool" => Some("bool"),
        "==" | "!=" | ">" | ">=" | "<" | "<=" => {
            let mixed = matches!((a, b), ("number", "ratio") | ("ratio", "number"));
            let equal = a == b && (numeric(a) || a == "timestamp" || op == "==" || op == "!=");
            (mixed || equal).then_some("bool")
        }
        "+" | "-" if a == b && numeric(a) => Some(a),
        "*" if a == "number" && numeric(b) => Some(b),
        "*" if b == "number" && numeric(a) => Some(a),
        "*" if matches!((a, b), ("price", "quantity") | ("quantity", "price")) => Some("money"),
        "*" if a == "ratio" && sized(b) => Some(b),
        "*" if b == "ratio" && sized(a) => Some(a),
        "/" if b == "number" && numeric(a) => Some(a),
        "/" if a == b && sized(a) => Some("ratio"),
        "/" if a == "money" && b == "quantity" => Some("price"),
        _ => None,
    };
    match found {
        Some(kind) => Ok(kind),
        None => fail(token, "E_UNIT", &format!("{a} {op} {b}: 호환되지 않는 타입입니다.")),
    }
}

#[derive(Default)]
struct Compiler {
    nodes: Vec<String>,
    outputs: Vec<String>,
    bindings: HashMap<String, Value>,
    names: HashSet<String>,
    guard: Option<i128>,
}

impl Compiler {
    fn node(&mut self, kind: &'static str, series: bool, code: String) -> Value {
        self.nodes.push(code);
        Value { index: self.nodes.len() - 1, kind, series, fixed: None }
    }

    fn expression(&mut self, e: &Expr) -> Result<Value> {
        let token = &e.token;
        match e.op {
            "literal" => match token.kind {
                "string" => {
                    let text = token.text[1..token.text.len() - 1].replace("\\\"", "\"").replace("\\\\", "\\");
                    Ok(self.node("string", false, format!("TEXT x{}", hex(&text))))
                }
                "number" => {
                    let (kind, value) = number(token)?;
                    let node = self.node(kind, false, format!("NUM {value}"));
                    Ok(Value { fixed: Some(value), ..node })
                }
                flag => Ok(self.node("bool", false, format!("FLAG {flag}"))),
            },
            "name" => {
                if let Some(value) = self.bindings.get(&e.name) {
                    return Ok(*value);
                }
                match field(&e.name) {
                    Some(kind) => Ok(self.node(kind, true, format!("FIELD {}", e.name))),
                    None => fail(token, "E_NAME", &format!("정의되지 않은 변수: {}", e.name)),
                }
            }
            "history" => {
                let (value, offset) = (self.expression(&e.args[0])?, self.expression(&e.args[1])?);
                let lag = integer(offset, token, 0, "E_HISTORY")?;
                if !value.series {
                    return fail(token, "E_HISTORY", "시계열만 이력을 참조할 수 있습니다.");
                }
                Ok(self.node(value.kind, true, format!("LAG {} {lag}", value.index)))
            }
            "call" => self.function(e),
            "neg" | "not" => {
                let value = self.expression(&e.args[0])?;
                if e.op == "neg" && numeric(value.kind) {
                    let node = self.node(value.kind, value.series, format!("NEG {}", value.index));
                    return Ok(Value { fixed: value.fixed.map(|v| -v), ..node });
                }
                if e.op == "not" && value.kind == "bool" {
                    return Ok(self.node("bool", value.series, format!("NOT {}", value.index)));
                }
                fail(token, "E_TYPE", "단항 연산자의 인자 타입이 맞지 않습니다.")
            }
            op => {
                let (a, b) = (self.expression(&e.args[0])?, self.expression(&e.args[1])?);
                let kind = binary_type(op, a.kind, b.kind, token)?;
                if op == "/" && b.fixed == Some(0) {
                    return fail(token, "E_ZERO", "0으로 나눌 수 없습니다.");
                }
                let fixed = match (op, a.fixed, b.fixed) {
                    ("+", Some(a), Some(b)) => Some(a + b),
                    ("-", Some(a), Some(b)) => Some(a - b),
                    ("*", Some(a), Some(b)) => Some(half_even(a * b, SCALE)),
                    _ => None,
                };
                if fixed.is_some_and(|v| !in_range(v)) {
                    return fail(token, "E_RANGE", "상수 연산의 범위를 초과했습니다.");
                }
                let code = match op {
                    "+" => "ADD",
                    "-" => "SUB",
                    "*" => "MUL",
                    "/" => "DIV",
                    "==" => "EQ",
                    "!=" => "NE",
                    ">" => "GT",
                    ">=" => "GE",
                    "<" => "LT",
                    "<=" => "LE",
                    "and" => "AND",
                    _ => "OR",
                };
                let node = self.node(kind, a.series || b.series, format!("{code} {} {}", a.index, b.index));
                Ok(Value { fixed, ..node })
            }
        }
    }

    fn function(&mut self, e: &Expr) -> Result<Value> {
        let (token, name) = (&e.token, e.token.text.as_str());
        if !window(name) && !matches!(name, "crosses_above" | "crosses_below") {
            return fail(token, "E_NAME", &format!("지원하지 않는 값 반환 함수: {name}"));
        }
        if e.args.len() != 2 {
            return fail(token, "E_ARITY", &format!("{name}에는 인자 두 개가 필요합니다."));
        }
        let (a, b) = (self.expression(&e.args[0])?, self.expression(&e.args[1])?);
        let code = name.to_uppercase();
        if window(name) {
            let size = integer(b, token, 1, if b.kind == "number" { "E_WINDOW" } else { "E_UNIT" })?;
            if !a.series || !matches!(a.kind, "price" | "quantity") {
                return fail(token, "E_TYPE", "가격 또는 거래량 시계열이 필요합니다.");
            }
            return Ok(self.node(a.kind, true, format!("{code} {} {size}", a.index)));
        }
        if !a.series || !b.series || a.kind != b.kind || !numeric(a.kind) {
            return fail(token, "E_UNIT", "단위가 같은 두 수치 시계열이 필요합니다.");
        }
        Ok(self.node("bool", true, format!("{code} {} {}", a.index, b.index)))
    }

    fn statements(&mut self, statements: &[Statement], condition: Option<usize>) -> Result<()> {
        for statement in statements {
            match statement {
                Statement::If(token, test, body) => {
                    let only_calls = body.iter().all(|s| matches!(s, Statement::Call(..)));
                    if condition.is_some() || body.is_empty() || !only_calls {
                        return fail(token, "E_SYNTAX", "if 본문에는 매수·매도만 쓸 수 있습니다.");
                    }
                    let test = self.expression(test)?;
                    if test.kind != "bool" {
                        return fail(token, "E_TYPE", "if 조건에는 논리식이 필요합니다.");
                    }
                    self.statements(body, Some(test.index))?;
                }
                Statement::Call(token, call) => self.action(token, &call.args, condition)?,
                Statement::Bind(token, value) | Statement::Signal(token, value) => {
                    let name = &token.text;
                    if reserved(name) || self.names.contains(name) {
                        return fail(token, "E_NAME", &format!("이미 사용 중인 이름: {name}"));
                    }
                    let value = self.expression(value)?;
                    self.names.insert(name.clone());
                    if matches!(statement, Statement::Bind(..)) {
                        self.bindings.insert(name.clone(), value);
                        self.outputs.push(format!("EVAL {}", value.index));
                    } else if value.kind == "bool" {
                        self.outputs.push(format!("SIGNAL x{} {}", hex(name), value.index));
                    } else {
                        return fail(token, "E_TYPE", "신호에는 논리식이 필요합니다.");
                    }
                }
            }
        }
        Ok(())
    }

    fn action(&mut self, token: &Token, args: &[Expr], condition: Option<usize>) -> Result<()> {
        match (token.text.as_str(), args, condition) {
            ("plot", [arg], None) => {
                let value = self.expression(arg)?;
                if !numeric(value.kind) || !value.series {
                    return fail(token, "E_TYPE", "plot에는 수치 시계열이 필요합니다.");
                }
                let label = if arg.op == "name" {
                    arg.name.clone()
                } else {
                    format!("plot_{}_{}", token.line, token.column)
                };
                self.outputs.push(format!("PLOT x{} {}", hex(&label), value.index));
                Ok(())
            }
            (name @ ("buy" | "sell"), [arg], Some(test)) => {
                let value = self.expression(arg)?;
                let shares = match value.fixed {
                    Some(v) if value.kind == "quantity" && v >= SCALE && v % SCALE == 0 => v / SCALE,
                    _ => return fail(token, "E_UNIT", "주문 수량은 1주 이상의 정수 상수여야 합니다."),
                };
                if name == "buy" && self.guard.is_none() {
                    return fail(token, "E_GUARD", "매수에는 guard { stop_loss = 3% }가 필요합니다.");
                }
                self.outputs.push(format!("{} {test} {shares}", name.to_uppercase()));
                Ok(())
            }
            (name, ..) => fail(token, "E_CALL", &format!("{name} 호출의 위치 또는 인자 수를 확인하세요.")),
        }
    }
}

pub fn compile_source(source: &str) -> Result<String> {
    let (period, guard, statements) = Parser::new(source)?.program()?;
    let (kind, minutes) = number(&period)?;
    if kind != "duration" || !(1..=65535).contains(&(minutes / SCALE)) {
        return fail(&period, "E_TYPE", "양의 정수 분 주기가 필요합니다.");
    }
    let mut compiler = Compiler::default();
    if let Some(guard) = guard {
        let value = compiler.expression(&guard)?;
        match value.fixed {
            Some(v) if value.kind == "ratio" && 0 < v && v < SCALE => compiler.guard = Some(v),
            _ => return fail(&guard.token, "E_GUARD", "손절은 0% 초과, 100% 미만의 상수여야 합니다."),
        }
    }
    compiler.statements(&statements, None)?;
    let mut out = format!("ALCHEMY 1 {} {}\n", minutes / SCALE, compiler.guard.unwrap_or(0));
    for line in compiler.nodes.iter().map(String::as_str).chain(["OUTPUTS"]).chain(compiler.outputs.iter().map(String::as_str)) {
        out.push_str(line);
        out.push('\n');
    }
    Ok(out)
}

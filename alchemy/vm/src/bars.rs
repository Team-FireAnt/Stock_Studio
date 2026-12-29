//! 시세 표를 한 봉씩 읽으면서 열과 순서가 맞는지 확인한다.

use std::collections::{HashMap, HashSet};
use std::io::BufRead;
use std::sync::Arc;

use crate::engine::{Bar, SCALE};
use crate::module::{is_stock_set_field, Module, Node, Output, Result, Value};

const FRACTION_DIGITS: usize = 6;
pub const TICKER: &str = "stock.ticker";
const IDENTITY_FIELDS: [&str; 4] = ["stock.exchange", TICKER, "market.name", "leader.ticker"];

pub struct InputBar {
    /// 시세 파일의 줄 번호. 첫 줄은 열 이름이라 첫 봉이 2다.
    pub row: usize,
    pub time: i64,
    pub bar: Bar,
}

struct Column {
    name: Arc<str>,
    /// 전략이 쓰지 않아도 봉을 확인하는 데 필요한 열은 읽는다.
    is_used: bool,
}

/// 시세 파일을 한 봉씩 읽으면서 순서와 종목이 맞는지 확인한다.
pub struct BarReader {
    input: Box<dyn BufRead>,
    /// 줄마다 새로 만들지 않고 다시 쓴다.
    line: String,
    columns: Vec<Column>,
    bar_seconds: i64,
    row: usize,
    /// 여러 종목의 봉을 시간순으로 섞어 받는지.
    allows_many_stocks: bool,
    identity: Option<[Option<Value>; IDENTITY_FIELDS.len()]>,
    /// 종목마다 마지막으로 읽은 마감 시각.
    previous_times: HashMap<String, i64>,
    latest_time: Option<i64>,
}

impl BarReader {
    /// `asks_graph`면 관계는 그래프 서버가 채우므로 시세의 열에서 읽지 않는다.
    pub fn new(
        mut input: Box<dyn BufRead>,
        module: &Module,
        asks_graph: bool,
        allows_many_stocks: bool,
    ) -> Result<Self> {
        let mut line = String::new();
        if !read_line(&mut input, &mut line)? {
            return Err("입력 헤더가 없습니다.".into());
        }
        let columns = parse_columns(&line)?;
        let mut required = find_required_fields(module);
        if asks_graph {
            replace_relation_fields(&columns, &mut required)?;
        }
        if allows_many_stocks {
            required.insert(TICKER);
        }
        check_required_columns(&columns, &required)?;
        let columns = columns
            .into_iter()
            .map(|name| Column {
                is_used: is_used(&name, &required),
                name: name.into(),
            })
            .collect();
        Ok(Self {
            input,
            line,
            columns,
            bar_seconds: i64::from(module.minutes) * 60,
            row: 1,
            allows_many_stocks,
            identity: None,
            previous_times: HashMap::new(),
            latest_time: None,
        })
    }

    pub fn has_column(&self, name: &str) -> bool {
        self.columns.iter().any(|column| &*column.name == name)
    }

    pub fn read_next(&mut self) -> Result<Option<InputBar>> {
        if !read_line(&mut self.input, &mut self.line)? {
            return Ok(None);
        }
        self.row += 1;
        let row = self.row;
        let bar = self.parse_bar()?;
        self.check_identity(&bar)?;
        let time = self.check_time(&bar)?;
        Ok(Some(InputBar { row, time, bar }))
    }

    fn parse_bar(&self) -> Result<Bar> {
        let row = self.row;
        let tab_count = self.line.bytes().filter(|&byte| byte == b'\t').count();
        if tab_count + 1 != self.columns.len() {
            return Err(format!("입력 {row}행의 열 개수가 다릅니다."));
        }
        let mut bar = Bar::with_capacity(self.columns.len());
        for (column, cell) in self.columns.iter().zip(self.line.split('\t')) {
            if column.is_used {
                let value = parse_value(&column.name, cell)
                    .map_err(|error| format!("입력 {row}행: {error}"))?;
                bar.insert(Arc::clone(&column.name), value);
            }
        }
        Ok(bar)
    }

    fn check_identity(&mut self, bar: &Bar) -> Result<()> {
        let identity = IDENTITY_FIELDS.map(|name| {
            let can_change = self.allows_many_stocks && name == TICKER;
            bar.get(name).filter(|_| !can_change)
        });
        let first = self
            .identity
            .get_or_insert_with(|| identity.map(Option::<&Value>::cloned));
        if first.each_ref().map(Option::as_ref) != identity {
            return Err(format!(
                "입력 {}행: 한 파일에는 같은 {}의 봉을 사용하세요.",
                self.row,
                if self.allows_many_stocks {
                    "시장·기준 종목"
                } else {
                    "종목·시장"
                }
            ));
        }
        Ok(())
    }

    fn check_time(&mut self, bar: &Bar) -> Result<i64> {
        let row = self.row;
        let Some(&Value::Number(time)) = bar.get("bar_close_time") else {
            return Err(format!("입력 {row}행: 마감 시각이 필요합니다."));
        };
        // 종목 코드가 없는 시세는 종목이 하나다.
        let code = read_stock_code(bar).unwrap_or_default();
        let previous = match self.previous_times.get_mut(code) {
            Some(previous) => Some(std::mem::replace(previous, time)),
            None => self.previous_times.insert(code.into(), time),
        };
        if previous.is_some_and(|previous| time <= previous) {
            return Err(format!(
                "입력 {row}행: 마감 시각은 중복 없이 증가해야 합니다."
            ));
        }
        // 뒤의 봉에서 번 돈으로 앞의 봉에서 사면 안 된다.
        if self.latest_time.is_some_and(|latest| time < latest) {
            return Err(format!(
                "입력 {row}행: 여러 종목의 봉은 마감 시각 순서로 섞어 넣어야 합니다."
            ));
        }
        if let Some(&Value::Number(open_time)) = bar.get("bar_open_time") {
            if time.checked_sub(open_time) != Some(self.bar_seconds) {
                return Err(format!("입력 {row}행: 봉 길이가 전략 주기와 다릅니다."));
            }
        }
        self.latest_time = Some(time);
        Ok(time)
    }
}

/// 한 줄을 줄바꿈 없이 읽는다. 더 읽을 줄이 없으면 `false`다.
fn read_line(input: &mut dyn BufRead, line: &mut String) -> Result<bool> {
    line.clear();
    let size = input.read_line(line).map_err(|error| error.to_string())?;
    if line.ends_with('\n') {
        line.pop();
        if line.ends_with('\r') {
            line.pop();
        }
    }
    Ok(size > 0)
}

fn is_used(name: &str, required: &HashSet<&str>) -> bool {
    required.contains(name) || name == "bar_open_time" || IDENTITY_FIELDS.contains(&name)
}

fn parse_columns(header: &str) -> Result<Vec<String>> {
    let columns = header
        .trim_start_matches('\u{feff}')
        .split('\t')
        .map(String::from)
        .collect::<Vec<_>>();
    let unique = columns.iter().collect::<HashSet<_>>();
    if unique.len() != columns.len() || columns.iter().any(String::is_empty) {
        return Err("중복되거나 비어 있는 입력 열 이름이 있습니다.".into());
    }
    Ok(columns)
}

pub fn find_required_fields(module: &Module) -> HashSet<&str> {
    let mut names = HashSet::from(["bar_close_time"]);
    for node in &module.nodes {
        if let Node::Field(name) = node {
            names.extend(find_source_columns(name));
        }
    }
    let has_order = module
        .outputs
        .iter()
        .any(|output| matches!(output, Output::Order(..) | Output::SellExpr { .. }));
    if has_order {
        names.extend(["open", "close"]);
    }
    names
}

/// 관계 열 대신, 서버에 물을 때 필요한 기준 종목 코드를 요구한다.
fn replace_relation_fields(columns: &[String], required: &mut HashSet<&str>) -> Result<()> {
    if let Some(column) = columns.iter().find(|column| is_stock_set_field(column)) {
        return Err(format!(
            "{column} 열과 --graph 중 하나만 쓰세요. 어느 쪽 관계를 쓸지 알 수 없습니다."
        ));
    }
    let field_count = required.len();
    required.retain(|name| !is_stock_set_field(name));
    if required.len() < field_count {
        required.insert("leader.ticker");
    }
    Ok(())
}

/// 전략이 쓰는 이름을 계산하는 데 필요한 시세 열. 보유 정보는 VM이 알고 있어 열이 없다.
fn find_source_columns(name: &str) -> Vec<&str> {
    match name {
        "stock" => vec!["stock.ticker"],
        "position.shares" | "position.avg_entry_price" => vec![],
        "position.return_pct" => vec!["close"],
        "change_from_prev_close_pct" => vec!["close", "prev_day_close"],
        "leader.change_from_prev_close_pct" => vec!["leader.close", "leader.prev_day_close"],
        _ => vec![name],
    }
}

fn check_required_columns(columns: &[String], required: &HashSet<&str>) -> Result<()> {
    let mut missing = required
        .iter()
        .copied()
        .filter(|name| !columns.iter().any(|column| column == name))
        .collect::<Vec<_>>();
    if missing.is_empty() {
        return Ok(());
    }
    missing.sort_unstable();
    Err(format!("필요한 입력 열: {}", missing.join(", ")))
}

fn parse_value(name: &str, input: &str) -> Result<Value> {
    if input.is_empty() {
        return Ok(Value::Missing);
    }
    if IDENTITY_FIELDS.contains(&name) || name == "market.sidecar.direction" {
        return Ok(Value::Text(input.into()));
    }
    // 오프라인 재생용으로 봉 시각에 조회한 응답을 그대로 넣을 수 있다.
    if is_stock_set_field(name) {
        return serde_json::from_str(input)
            .map(Value::stock_set)
            .map_err(|_| format!("{name}에는 종목코드 문자열 배열 또는 null이 필요합니다."));
    }
    if name.starts_with("stock.vi.") || name.starts_with("market.sidecar.") {
        return input
            .parse::<bool>()
            .map(Value::Bool)
            .map_err(|_| format!("{name}에는 true 또는 false가 필요합니다: {input}"));
    }
    if name == "bar_open_time" || name == "bar_close_time" {
        return input
            .parse::<i64>()
            .map(Value::Number)
            .map_err(|_| format!("잘못된 Unix 초: {input}"));
    }
    parse_market_number(name, input).map(Value::Number)
}

fn parse_market_number(name: &str, input: &str) -> Result<i64> {
    let number = parse_scaled(input)?;
    let is_count = matches!(name, "volume" | "day_volume");
    let has_fraction = i128::from(number) % SCALE != 0;
    if number < 0 || (is_count && has_fraction) {
        return Err(format!("{name}에 유효하지 않은 입력: {input}"));
    }
    if matches!(name, "open" | "close" | "high" | "low" | "leader.close") && number == 0 {
        return Err(format!("{name}에는 양의 가격이 필요합니다."));
    }
    Ok(number)
}

/// 소수를 VM이 쓰는 백만 배 정수로 바꾼다. 부동소수점을 거치면 값이 달라질 수 있다.
pub fn parse_scaled(text: &str) -> Result<i64> {
    let create_error = || format!("올바르지 않은 수치: {text}");
    let unsigned = text.strip_prefix('-').unwrap_or(text);
    let (whole, fraction) = unsigned.split_once('.').unwrap_or((unsigned, ""));
    let has_only_digits = whole
        .bytes()
        .chain(fraction.bytes())
        .all(|byte| byte.is_ascii_digit());
    if whole.is_empty()
        || fraction.len() > FRACTION_DIGITS
        || unsigned.ends_with('.')
        || !has_only_digits
    {
        return Err(create_error());
    }
    let whole = whole.parse::<i64>().map_err(|_| create_error())?;
    let fraction = if fraction.is_empty() {
        0
    } else {
        format!("{fraction:0<FRACTION_DIGITS$}")
            .parse::<i128>()
            .map_err(|_| create_error())?
    };
    let magnitude = i128::from(whole) * SCALE + fraction;
    let signed = if text.starts_with('-') {
        -magnitude
    } else {
        magnitude
    };
    i64::try_from(signed).map_err(|_| create_error())
}

pub fn read_stock_code(bar: &Bar) -> Option<&str> {
    match bar.get(TICKER) {
        Some(Value::Text(code)) => Some(code),
        _ => None,
    }
}

//! 끝난 봉의 TSV를 읽는다(명세 10.3). 줄마다 열과 순서가 맞는지 확인하고, 틀린 봉을 말없이 넘기지 않는다.

use std::collections::{HashMap, HashSet};

use alchemy_module::fixed::{parse_decimal, DecimalError};
use alchemy_module::json::Json;
use alchemy_module::time::is_valid;
use alchemy_vm::bar::{pack_relation, Bar, Column, Form};
use alchemy_vm::plan::Plan;
use alchemy_vm::runner::{Runner, StopMode};

const CLOSE_TIME: &str = "bar_close_time";
/// 실행하는 동안 바뀌지 않아야 하는 열. 종목 코드는 여러 종목을 섞어 받을 때만 바뀔 수 있다.
const FIXED: [Column; 4] = [
    Column::StockTicker,
    Column::StockExchange,
    Column::MarketName,
    Column::LeaderTicker,
];

/// 줄을 읽는 방법.
pub struct TableOptions {
    /// 여러 종목의 봉을 섞어 받는다.
    pub allows_many_stocks: bool,
    /// 종목마다 나누거나 거래정지를 찾으려면 종목 코드가 있어야 한다.
    pub needs_code: bool,
    /// 전략이 쓰지 않아도 시가와 종가를 읽는다.
    pub needs_prices: bool,
    /// 관계를 서버에 물으므로 표에서 읽지 않는다.
    pub asks_graph: bool,
}

pub struct Table {
    cells: Vec<Cell>,
    bar_seconds: i64,
    options: TableOptions,
    /// 코드에 적힌 기준 종목의 글자 번호.
    leader: Option<i64>,
    fixed: [Option<Option<i64>>; FIXED.len()],
    stocks: HashMap<Vec<u8>, Stock>,
    latest_time: Option<i64>,
    relations: [Relation; 2],
}

/// 열 하나를 어떻게 쓰는지.
#[derive(Clone, Copy)]
enum Cell {
    /// 전략이 쓰지 않는 열. 내용을 보지 않는다.
    Skip,
    CloseTime,
    Read(Column),
}

struct Stock {
    index: usize,
    last_time: i64,
}

/// 표의 한 줄. 어느 종목의 자리인지는 아직 찾지 않았다.
struct Row<'l> {
    code: &'l [u8],
    bar: Bar,
    relations: [Option<&'l [u8]>; 2],
}

/// 관계는 날마다 거의 바뀌지 않는다. 앞줄과 같은 글자면 다시 읽지 않는다.
#[derive(Default)]
struct Relation {
    text: Vec<u8>,
    codes: Option<HashSet<String>>,
}

pub enum RowError {
    /// 이미 지나간 때의 봉. 켜 둔 매매 전략은 이런 줄만 버리고 계속한다.
    Late(String),
    Broken(String),
}

impl RowError {
    pub fn into_message(self) -> String {
        match self {
            Self::Late(message) | Self::Broken(message) => message,
        }
    }
}

impl From<String> for RowError {
    fn from(message: String) -> Self {
        Self::Broken(message)
    }
}

impl Table {
    pub fn new(
        header: &[u8],
        plan: &Plan,
        runner: &mut Runner,
        options: TableOptions,
    ) -> Result<Self, String> {
        let header = std::str::from_utf8(header)
            .map_err(|_| "입력의 첫 줄이 UTF-8이 아닙니다. UTF-8로 저장하세요.")?;
        let names = header
            .trim_start_matches('\u{feff}')
            .split('\t')
            .collect::<Vec<_>>();
        let distinct = names.iter().collect::<HashSet<_>>();
        if distinct.len() != names.len() || names.iter().any(|name| name.is_empty()) {
            return Err("중복되거나 비어 있는 입력 열 이름이 있습니다.".into());
        }
        let mut required = plan.module.required_columns();
        if options.asks_graph {
            let is_relation = |name: &str| name == "leader.suppliers" || name == "leader.customers";
            if let Some(name) = names.iter().find(|name| is_relation(name)) {
                return Err(format!(
                    "{name} 열과 --graph 중 하나만 쓰세요. 어느 쪽 관계를 쓸지 알 수 없습니다."
                ));
            }
            required.retain(|name| !is_relation(name));
        }
        if options.needs_code {
            required.insert("stock.ticker");
        }
        if options.needs_prices {
            required.extend(["open", "close"]);
        }
        if runner.settings().stop_mode == StopMode::BarLowEstimate
            && plan.module.stop_loss.is_some()
        {
            required.insert("low");
        }
        let missing = required
            .iter()
            .copied()
            .filter(|name| !names.contains(name))
            .collect::<Vec<_>>();
        if !missing.is_empty() {
            return Err(format!("필요한 입력 열: {}", missing.join(", ")));
        }
        let cells = names
            .iter()
            .map(|name| match Column::find(name) {
                _ if *name == CLOSE_TIME => Cell::CloseTime,
                Some(column)
                    if required.contains(name)
                        || column == Column::BarOpenTime
                        || FIXED.contains(&column) =>
                {
                    Cell::Read(column)
                }
                _ => Cell::Skip,
            })
            .collect();
        let leader = plan.module.leader.as_deref();
        Ok(Self {
            cells,
            bar_seconds: plan.bar_seconds(),
            options,
            leader: leader.map(|leader| runner.texts().id(leader)),
            fixed: [None; FIXED.len()],
            stocks: HashMap::new(),
            latest_time: None,
            relations: Default::default(),
        })
    }

    /// 한 줄을 봉으로 바꾸고, 그 종목의 자리와 함께 준다.
    pub fn read(&mut self, line: &[u8], runner: &mut Runner) -> Result<(usize, Bar), RowError> {
        let row = self.read_row(line, runner)?;
        let stock = self.find_stock(row.code, row.bar.close_time, runner)?;
        let bar = self.fill_relations(row, runner.code(stock))?;
        Ok((stock, bar))
    }

    /// 만들어지는 봉을 읽는다. 끝난 봉의 순서에는 넣지 않는다. 봉을 받은 적이 없는 종목이면 `None`이다.
    pub fn read_forming(
        &mut self,
        line: &[u8],
        runner: &mut Runner,
    ) -> Result<Option<(usize, Bar)>, RowError> {
        let row = self.read_row(line, runner)?;
        let Some(stock) = self.stocks.get(row.code).map(|stock| stock.index) else {
            return Ok(None);
        };
        let bar = self.fill_relations(row, runner.code(stock))?;
        Ok(Some((stock, bar)))
    }

    fn read_row<'l>(&mut self, line: &'l [u8], runner: &mut Runner) -> Result<Row<'l>, RowError> {
        let mut bar = Bar::new(0, 0);
        let mut close_time = None;
        let mut code: &'l [u8] = b"";
        let mut relations: [Option<&'l [u8]>; 2] = [None; 2];
        let mut texts = line.split(|byte| *byte == b'\t');
        for cell in &self.cells {
            let Some(text) = texts.next() else {
                return Err(wrong_width());
            };
            let column = match cell {
                Cell::Skip => continue,
                Cell::CloseTime => {
                    close_time = read_time(text)?;
                    continue;
                }
                Cell::Read(column) => *column,
            };
            if text.is_empty() {
                continue;
            }
            match column.form() {
                Form::Price | Form::Amount | Form::Count => {
                    bar.set(column, Some(read_number(column, text)?));
                }
                Form::Time => bar.set(column, read_time(text)?),
                Form::Flag => bar.set(column, Some(read_flag(column, text)?)),
                Form::Relation => {
                    relations[usize::from(column == Column::LeaderCustomers)] = Some(text);
                }
                Form::Text => {
                    if column == Column::StockTicker {
                        code = text;
                    }
                    let text = read_text(column, text)?;
                    bar.set(column, Some(runner.texts().id(text)));
                }
                Form::Fill => {}
            }
        }
        if texts.next().is_some() {
            return Err(wrong_width());
        }
        let close_time = close_time.ok_or_else(|| "마감 시각이 필요합니다.".to_string())?;
        if self.options.needs_code && code.trim_ascii().is_empty() {
            return Err(RowError::Broken(
                "stock.ticker가 비어 있어 종목별 보유나 거래정지를 확인할 수 없습니다.".into(),
            ));
        }
        self.check_fixed(&bar)?;
        bar.close_time = close_time;
        bar.open_time = close_time - self.bar_seconds;
        if bar
            .get(Column::BarOpenTime)
            .is_some_and(|open_time| open_time != bar.open_time)
        {
            return Err(RowError::Broken("봉 길이가 전략 주기와 다릅니다.".into()));
        }
        Ok(Row {
            code,
            bar,
            relations,
        })
    }

    fn fill_relations(&mut self, row: Row<'_>, stock: &str) -> Result<Bar, String> {
        let mut bar = row.bar;
        for (index, text) in row.relations.iter().enumerate() {
            if let Some(text) = text {
                let column = [Column::LeaderSuppliers, Column::LeaderCustomers][index];
                let packed = self.relations[index].read(column, text, stock)?;
                bar.set(column, packed);
            }
        }
        Ok(bar)
    }

    fn check_fixed(&mut self, bar: &Bar) -> Result<(), String> {
        for (known, column) in self.fixed.iter_mut().zip(FIXED) {
            if column == Column::StockTicker && self.options.allows_many_stocks {
                continue;
            }
            let value = bar.get(column);
            if *known.get_or_insert(value) != value {
                return Err(format!(
                    "{}이(가) 앞의 봉과 다릅니다. 한 파일에는 같은 값의 봉만 넣으세요.",
                    column.name()
                ));
            }
        }
        let leader = bar.get(Column::LeaderTicker);
        if self.leader.is_some() && leader.is_some() && leader != self.leader {
            return Err(
                "leader.ticker가 코드에 적힌 기준 종목과 다릅니다. leader 줄이나 입력을 고치세요."
                    .into(),
            );
        }
        Ok(())
    }

    fn find_stock(
        &mut self,
        code: &[u8],
        time: i64,
        runner: &mut Runner,
    ) -> Result<usize, RowError> {
        // 뒤의 봉에서 번 돈으로 앞의 봉에서 사면 안 된다.
        let is_behind = self.latest_time.is_some_and(|latest| time < latest);
        let stock = self.stocks.get_mut(code);
        if stock.as_ref().is_some_and(|stock| time <= stock.last_time) {
            return Err(RowError::Late(
                "마감 시각은 중복 없이 증가해야 합니다.".into(),
            ));
        }
        if is_behind {
            return Err(RowError::Late(
                "여러 종목의 봉은 마감 시각 순서로 섞어 넣어야 합니다.".into(),
            ));
        }
        self.latest_time = Some(time);
        if let Some(stock) = stock {
            stock.last_time = time;
            return Ok(stock.index);
        }
        let index = runner.stock(read_text(Column::StockTicker, code)?);
        let stock = Stock {
            index,
            last_time: time,
        };
        self.stocks.insert(code.to_vec(), stock);
        Ok(index)
    }
}

impl Relation {
    fn read(&mut self, column: Column, text: &[u8], stock: &str) -> Result<Option<i64>, String> {
        if self.text != text {
            self.codes = parse_codes(text).ok_or_else(|| {
                format!(
                    "{}에는 종목코드 문자열 배열 또는 null이 필요합니다.",
                    column.name()
                )
            })?;
            self.text = text.to_vec();
        }
        let codes = self.codes.as_ref();
        Ok(codes.map(|codes| pack_relation(codes.iter().map(String::as_str), Some(stock))))
    }
}

/// `["990010"]`, `[]`, `null`을 읽는다. 다른 모양이면 바깥이 `None`이다.
pub fn parse_codes(text: &[u8]) -> Option<Option<HashSet<String>>> {
    match Json::parse(std::str::from_utf8(text).ok()?).ok()? {
        Json::Null => Some(None),
        Json::Array(items) => items
            .iter()
            .map(|item| item.as_str().map(str::to_string))
            .collect::<Option<HashSet<_>>>()
            .map(Some),
        _ => None,
    }
}

fn wrong_width() -> RowError {
    RowError::Broken("열 개수가 첫 줄과 다릅니다.".into())
}

fn read_text(column: Column, text: &[u8]) -> Result<&str, String> {
    std::str::from_utf8(text).map_err(|_| format!("{}이(가) UTF-8이 아닙니다.", column.name()))
}

fn show(text: &[u8]) -> String {
    String::from_utf8_lossy(text).chars().take(40).collect()
}

fn read_time(text: &[u8]) -> Result<Option<i64>, String> {
    if text.is_empty() {
        return Ok(None);
    }
    std::str::from_utf8(text)
        .ok()
        .and_then(|text| text.parse().ok())
        .filter(|time| is_valid(*time))
        .map(Some)
        .ok_or_else(|| {
            format!(
                "시각은 Unix 초로 적어야 합니다. 밀리초가 아닌지 확인하세요: {}",
                show(text)
            )
        })
}

fn read_flag(column: Column, text: &[u8]) -> Result<i64, String> {
    match text {
        b"true" => Ok(1),
        b"false" => Ok(0),
        _ => Err(format!(
            "{}에는 true 또는 false가 필요합니다: {}",
            column.name(),
            show(text)
        )),
    }
}

fn read_number(column: Column, text: &[u8]) -> Result<i64, String> {
    let number = parse_decimal(text).map_err(|error| match error {
        DecimalError::Malformed => "단위 없는 0 이상의 수가 필요합니다.",
        DecimalError::TooPrecise => "소수는 여섯 자리까지 적을 수 있습니다.",
        DecimalError::OutOfRange => "담을 수 있는 수의 범위를 넘었습니다.",
    });
    number
        .and_then(|number| column.check_number(number).map(|()| number))
        .map_err(|error| format!("{}: {error} 적힌 것: {}", column.name(), show(text)))
}

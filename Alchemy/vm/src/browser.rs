//! 화면과 주고받는 JSON을 실행기의 말로 바꾸는 유일한 곳이다.
//! 모양은 `docs/interfaces.md` 5장, 화면 명세 8.2, 명세 10.4에 있다. 바꾸려면 화면을 만드는 사람과 먼저 정한다.
//!
//! `run`은 끝난 봉으로 백테스트를 하고, `evaluate`는 차트에 그릴 값을 구한다.
//! `Sessions`는 `evaluate`의 계산을 이어받아 새 봉만 더 넣는다.

use std::collections::{BTreeSet, HashMap};
use std::sync::Arc;

use alchemy_compiler::compile;
use alchemy_module::fixed::SCALE;
use alchemy_module::json::{Json, JsonWriter};
use alchemy_module::time::parse_rfc3339;
use alchemy_module::{Output, Side, Unit};

use crate::account::{Costs, Holding};
use crate::assemble::{
    Assembler, Candle, Interval, Leader, LeaderBar, Progress, RelationSnapshot, TradeRecord,
};
use crate::bar::{Bar, Column};
use crate::events::{Event, Fill, UnfilledOrder};
use crate::orders::{Condition, Order};
use crate::plan::Plan;
use crate::report::{
    order_type, write_conditions, write_failure, write_holding, write_money, write_value, Extras,
    Failure, Report,
};
use crate::runner::{Execution, Runner, Settings, TraceRequest, View};
use crate::turn::explain_condition;

/// 화면에 줄 답. 선의 값은 JSON에 적지 않고 따로 준다.
#[derive(Debug, Clone, Default)]
pub struct Answer {
    pub json: String,
    /// 선마다 이번에 넣은 봉의 수만큼 이어 놓는다. 모르는 자리는 NaN이다.
    pub values: Vec<f64>,
}

/// 코드를 검사한다. 답은 명세 4.10과 화면 명세 8.2의 "코드 검사의 결과"다.
pub fn check(source: &str) -> String {
    alchemy_compiler::check(source)
}

/// 봉을 한 번에 넣고 값을 구한다.
pub fn evaluate(request: &str) -> Answer {
    match Session::open(request) {
        Ok((_, answer)) => answer,
        Err(failure) => refuse(&failure),
    }
}

/// 이어받는 계산들. 번호는 다시 쓰지 않는다.
#[derive(Default)]
pub struct Sessions {
    last: u32,
    open: HashMap<u32, Session>,
}

impl Sessions {
    /// 계산을 시작하고 그 번호를 준다. 시작하지 못했으면 번호는 0이다.
    pub fn open(&mut self, request: &str) -> (u32, Answer) {
        match Session::open(request) {
            Ok((session, answer)) => {
                self.last += 1;
                self.open.insert(self.last, session);
                (self.last, answer)
            }
            Err(failure) => (0, refuse(&failure)),
        }
    }

    /// 끝난 봉을 더 넣고, 더 넣은 봉의 값만 준다.
    pub fn push(&mut self, session: u32, bars: &str) -> Answer {
        let Some(session) = self.open.get_mut(&session) else {
            return refuse(&Failure::Run(LOST_SESSION.into()));
        };
        session
            .push_text(bars)
            .unwrap_or_else(|failure| refuse(&failure))
    }

    /// 만들어지는 봉의 값을 구한다. 상태는 그대로다.
    pub fn peek(&mut self, session: u32, bars: &str) -> Answer {
        let Some(session) = self.open.get_mut(&session) else {
            return refuse(&Failure::Run(LOST_SESSION.into()));
        };
        session
            .peek_text(bars)
            .unwrap_or_else(|failure| refuse(&failure))
    }

    pub fn close(&mut self, session: u32) {
        self.open.remove(&session);
    }
}

const LOST_SESSION: &str = "이어받을 계산이 없습니다. open으로 처음부터 다시 계산하세요.";

type Outcome<T> = Result<T, Failure>;

/// 종목 하나의 이어받는 계산.
struct Session {
    plan: Arc<Plan>,
    runner: Runner,
    assembler: Assembler,
    leader: Leader,
    progress: Progress,
    code: String,
    needed: Needed,
    /// 선마다 안의 정수를 몇으로 나누면 화면의 값인지. 비율은 %로 준다.
    divisors: Vec<f64>,
    view: View,
    /// 계산하다 멈췄으면 그 까닭. 뒤의 봉을 이어 넣을 수 없다.
    failure: Option<Failure>,
}

const STOCK: usize = 0;

/// 봉 여러 개에서 나온 그림과 주문.
#[derive(Default)]
struct Drawing {
    bars: usize,
    values: Vec<f64>,
    markers: Vec<(i64, usize, Option<i64>)>,
    hlines: Vec<(usize, Option<i64>)>,
    orders: Vec<(i64, EndedOrder)>,
}

/// 체결됐거나 체결되지 않고 끝난 주문.
enum EndedOrder {
    Filled(Box<Fill>),
    Unfilled(Box<UnfilledOrder>),
}

impl Session {
    fn open(request: &str) -> Outcome<(Self, Answer)> {
        let request =
            Json::parse(request).map_err(|error| format!("요청을 읽지 못했습니다: {error}"))?;
        let source = read_text(&request, "source")?;
        let compiled = compile(source)?;
        let plan = Arc::new(Plan::new(compiled.module)?);
        let needed = Needed::find(&plan)?;
        let code = read_text(&request, "code")?.to_string();
        let bars = request
            .get("bars")
            .ok_or_else(|| "요청에 bars가 필요합니다.".to_string())?;
        let interval = read_interval(bars)?;

        let mut settings = Settings::new(&plan);
        settings.is_intraday = interval.is_intraday();
        let position = request
            .get_known("position")
            .map(read_position)
            .transpose()?;
        if position.is_some() {
            settings.execution = Execution::Frozen;
        }
        let mut runner = Runner::new(Arc::clone(&plan), settings, None);
        runner.stock(&code);
        if let Some(holding) = position {
            runner.set_holding(STOCK, holding);
        }
        let ticker = runner.texts().id(&code);
        let mut assembler = Assembler::new(&plan, ticker, interval);
        if let Some(relations) = request.get_known("relations") {
            assembler.set_relations(&code, &read_relations(relations)?);
        }
        if let Some(orders) = request.get_known("orders") {
            assembler.set_trades(read_trades(orders, &code)?);
        }
        let mut session = Self {
            divisors: find_divisors(&plan),
            plan,
            runner,
            assembler,
            leader: Leader::default(),
            progress: Progress::default(),
            code,
            needed,
            view: View::default(),
            failure: None,
        };
        let answer = session.push(bars)?;
        Ok((session, answer))
    }

    fn push_text(&mut self, bars: &str) -> Outcome<Answer> {
        if let Some(failure) = &self.failure {
            return Err(failure.clone());
        }
        let bars = parse_bars(bars)?;
        let answer = self.push(&bars);
        self.failure = answer.as_ref().err().cloned();
        answer
    }

    fn push(&mut self, bars: &Json<'_>) -> Outcome<Answer> {
        let (candles, leader_bars) = self.read_bars(bars)?;
        for bar in leader_bars {
            self.leader.add(bar);
        }
        let mut drawing = Drawing::new(self.divisors.len(), candles.len());
        let mut last = None;
        for (index, candle) in candles.iter().enumerate() {
            let bar = self
                .assembler
                .build(candle, &mut self.leader, &mut self.progress)
                .map_err(|error| at_bar(index, error))?;
            self.runner
                .push(STOCK, &bar, &mut self.view)
                .map_err(|error| at_bar(index, error))?;
            drawing.add(index, bar.close_time, &mut self.view.events, &self.divisors);
            last = Some(bar);
        }
        let holding = &self.runner.trading(STOCK).holding;
        Ok(self.answer(drawing, holding, last.as_ref()))
    }

    fn peek_text(&mut self, bars: &str) -> Outcome<Answer> {
        if let Some(failure) = &self.failure {
            return Err(failure.clone());
        }
        let bars = parse_bars(bars)?;
        let (candles, leader_bars) = self.read_bars(&bars)?;
        // 만들어지는 봉은 하나다. 여럿을 주면 앞의 것을 이어받지 못해 값이 어긋난다.
        let [candle] = candles[..] else {
            return Err(Failure::Run(
                "peek에는 만들어지는 봉 하나만 넣으세요. 끝난 봉은 push로 넣습니다.".into(),
            ));
        };
        let mut leader = self.leader.clone();
        for bar in leader_bars {
            leader.add(bar);
        }
        let mut progress = self.progress;
        let bar = self.assembler.build(&candle, &mut leader, &mut progress)?;
        let trading = self.runner.peek(STOCK, &bar, &mut self.view)?;
        let mut drawing = Drawing::new(self.divisors.len(), 1);
        drawing.add(0, bar.close_time, &mut self.view.events, &self.divisors);
        Ok(self.answer(drawing, &trading.holding, Some(&bar)))
    }

    /// `[계산할 종목의 봉, 기준 종목의 봉]`을 읽는다.
    fn read_bars(&self, bars: &Json<'_>) -> Outcome<(Vec<Candle>, Vec<LeaderBar>)> {
        let sets = bars
            .as_array()
            .filter(|sets| !sets.is_empty())
            .ok_or_else(|| "bars는 [계산할 종목의 봉, 기준 종목의 봉]이어야 합니다.".to_string())?;
        check_code(&sets[0], &self.code)?;
        let candles = read_candles(&sets[0], &self.needed.stock)?;
        if self.needed.leader.is_empty() {
            return Ok((candles, Vec::new()));
        }
        let declared = self.plan.module.leader.as_deref().unwrap_or_default();
        let leader = sets.get(1).ok_or_else(|| {
            format!("기준 종목 {declared}의 봉이 필요합니다. bars의 두 번째에 넣으세요.")
        })?;
        check_code(leader, declared)?;
        let leader_bars = read_candles(leader, &self.needed.leader)?
            .into_iter()
            .map(|candle| LeaderBar {
                close_time: candle.close_time,
                close: candle.close,
                prev_day_close: candle.prev_day_close,
            })
            .collect();
        Ok((candles, leader_bars))
    }

    /// `last`는 마지막 봉이다. `view`에는 그 봉의 값이 남아 있다.
    fn answer(&self, drawing: Drawing, holding: &Holding, last: Option<&Bar>) -> Answer {
        let conditions: Vec<Condition> = match last {
            Some(_) => self
                .plan
                .conditions
                .iter()
                .map(|node| explain_condition(&self.plan, &self.view.cells, *node))
                .collect(),
            None => Vec::new(),
        };
        let mut writer = JsonWriter::new();
        writer.begin_object();
        writer.key("ok");
        writer.bool(true);
        drawing.write(&mut writer, &self.plan, &self.code);
        writer.key("conditions");
        write_conditions(&mut writer, &self.plan, &conditions);
        writer.key("position");
        write_holding(
            &mut writer,
            holding,
            last.and_then(|bar| bar.get(Column::Close)),
        );
        writer.key("errors");
        writer.begin_array();
        writer.end_array();
        writer.end_object();
        Answer {
            json: writer.into_string(),
            values: drawing.values,
        }
    }
}

impl Drawing {
    fn new(plots: usize, bars: usize) -> Self {
        Self {
            bars,
            values: vec![f64::NAN; plots * bars],
            ..Self::default()
        }
    }

    fn add(&mut self, index: usize, time: i64, events: &mut Vec<Event>, divisors: &[f64]) {
        let mut plot = 0;
        for event in events.drain(..) {
            match event {
                Event::Plot { value, .. } => {
                    if let Some(value) = value {
                        self.values[plot * self.bars + index] = value as f64 / divisors[plot];
                    }
                    plot += 1;
                }
                Event::Marker { output, price } => self.markers.push((time, output, price)),
                Event::Hline { output, value } => self.hlines.push((output, value)),
                Event::Fill(fill) => self.orders.push((time, EndedOrder::Filled(fill))),
                Event::Unfilled(unfilled) => {
                    self.orders.push((time, EndedOrder::Unfilled(unfilled)));
                }
                // 화면은 차트에 그릴 것만 받는다. 신호는 조건으로 보여 준다.
                _ => {}
            }
        }
    }

    fn write(&self, writer: &mut JsonWriter<'_>, plan: &Plan, code: &str) {
        let outputs = &plan.module.outputs;
        let text = |writer: &mut JsonWriter<'_>, name: &str, text: &str| {
            writer.key(name);
            writer.string(text);
        };
        writer.key("plots");
        writer.begin_array();
        for output in outputs {
            if let Output::Plot {
                name,
                node,
                color,
                panel,
            } = output
            {
                writer.begin_object();
                text(writer, "name", name);
                text(writer, "color", color);
                text(writer, "panel", panel);
                text(writer, "unit", plan.module.unit(*node).text());
                writer.end_object();
            }
        }
        writer.end_array();
        writer.key("markers");
        writer.begin_array();
        for (time, output, price) in &self.markers {
            if let Output::Marker {
                label,
                color,
                shape,
                ..
            } = &outputs[*output]
            {
                writer.begin_object();
                writer.key("t");
                writer.integer(*time);
                text(writer, "label", label);
                text(writer, "color", color);
                text(writer, "shape", shape);
                writer.key("price");
                writer.optional_scaled(*price);
                writer.end_object();
            }
        }
        writer.end_array();
        writer.key("hlines");
        writer.begin_array();
        for (output, value) in &self.hlines {
            if let Output::Hline { node, color, panel } = &outputs[*output] {
                let unit = plan.module.unit(*node);
                writer.begin_object();
                writer.key("value");
                write_value(writer, *value, unit);
                text(writer, "color", color);
                text(writer, "panel", panel);
                text(writer, "unit", unit.text());
                writer.end_object();
            }
        }
        writer.end_array();
        writer.key("orders");
        writer.begin_array();
        for (time, ended) in &self.orders {
            ended.write(writer, plan, code, *time);
        }
        writer.end_array();
    }
}

impl EndedOrder {
    /// 백테스트 결과의 `orders`와 같은 모양이다(화면 명세 8.2, #169). `time`은 끝난 봉의 시각이다.
    fn write(&self, writer: &mut JsonWriter<'_>, plan: &Plan, code: &str, time: i64) {
        writer.begin_object();
        writer.key("code");
        writer.string(code);
        match self {
            Self::Filled(fill) => {
                write_order_terms(writer, plan, &fill.order, fill.shares);
                writer.key("filled_t");
                writer.integer(time);
                writer.key("price");
                writer.scaled(fill.price);
                writer.key("fee");
                write_money(writer, Some(fill.fee));
                writer.key("tax");
                write_money(writer, Some(fill.tax));
                writer.key("unfilled");
                writer.null();
            }
            Self::Unfilled(unfilled) => {
                write_order_terms(writer, plan, &unfilled.order, unfilled.order.remaining());
                for name in ["filled_t", "price"] {
                    writer.key(name);
                    writer.null();
                }
                for name in ["fee", "tax"] {
                    writer.key(name);
                    writer.integer(0);
                }
                writer.key("unfilled");
                writer.string(unfilled.cause.text());
                if let Some(near) = unfilled.near {
                    writer.key("near_prices");
                    writer.begin_array();
                    for price in near {
                        writer.optional_scaled(price);
                    }
                    writer.end_array();
                }
            }
        }
        // 거래의 번호는 백테스트의 거래 목록에서 센다. 미리 보기에는 그 목록이 없다.
        writer.key("trade_no");
        writer.null();
        writer.end_object();
    }
}

fn write_order_terms(writer: &mut JsonWriter<'_>, plan: &Plan, order: &Order, shares: i64) {
    writer.key("side");
    writer.string(order.side.name());
    writer.key("shares");
    writer.integer(shares);
    writer.key("reason");
    writer.string(order.reason.name());
    writer.key("order_type");
    writer.string(order_type(order));
    writer.key("limit_price");
    writer.optional_scaled(order.limit.map(|limit| limit.price));
    writer.key("expires_t");
    writer.optional_integer(order.limit.map(|limit| limit.expires_at));
    writer.key("ordered_t");
    writer.integer(order.ordered_at);
    writer.key("signal_price");
    writer.optional_scaled(order.signal_price);
    writer.key("conditions");
    write_conditions(writer, plan, &order.conditions);
}

/// 계산하지 못했을 때의 답. 같은 모양이고 목록은 모두 비어 있다. 보유도 알 수 없다.
fn refuse(failure: &Failure) -> Answer {
    let mut writer = JsonWriter::new();
    writer.begin_object();
    writer.key("ok");
    writer.bool(false);
    for name in ["plots", "markers", "hlines", "orders", "conditions"] {
        writer.key(name);
        writer.begin_array();
        writer.end_array();
    }
    writer.key("position");
    writer.null();
    writer.key("errors");
    failure.write(&mut writer);
    writer.end_object();
    Answer {
        json: writer.into_string(),
        values: Vec::new(),
    }
}

fn find_divisors(plan: &Plan) -> Vec<f64> {
    let plots = plan
        .module
        .outputs
        .iter()
        .filter_map(|output| match output {
            Output::Plot { node, .. } => Some(plan.module.unit(*node)),
            _ => None,
        });
    plots
        .map(|unit| match unit {
            Unit::Percent => SCALE as f64 / 100.0,
            _ => SCALE as f64,
        })
        .collect()
}

fn at_bar(index: usize, error: String) -> String {
    format!("{}번째 봉: {error}", index + 1)
}

/// 전략이 읽는 것을 구하는 데 화면의 어느 칸이 필요한지.
#[derive(Debug, Default)]
struct Needed {
    /// 계산할 종목의 봉에 있어야 하는 칸.
    stock: BTreeSet<&'static str>,
    /// 기준 종목의 봉에 있어야 하는 칸. 비었으면 기준 종목의 봉은 필요 없다.
    leader: BTreeSet<&'static str>,
    relations: bool,
}

impl Needed {
    fn find(plan: &Plan) -> Result<Self, String> {
        let mut needed = Self::default();
        for column in plan.module.required_columns() {
            let cell = match column {
                "bar_close_time" | "bar_open_time" => "t",
                "open" | "day_open" => "open",
                "high" | "day_high" => "high",
                "low" | "day_low" => "low",
                "close" => "close",
                "volume" | "day_volume" => "volume",
                "traded_value" | "day_traded_value" => "value",
                "prev_day_close" => "prev_close",
                "leader.close" => {
                    needed.leader.insert("close");
                    continue;
                }
                "leader.prev_day_close" => {
                    needed.leader.insert("prev_close");
                    continue;
                }
                "leader.suppliers" | "leader.customers" => {
                    needed.relations = true;
                    continue;
                }
                "stock.ticker" | "leader.ticker" => continue,
                _ if column.starts_with("fill.") => continue,
                _ => {
                    return Err(format!(
                        "{column}은(는) 우리 시세에 없어 계산할 수 없습니다. 이 값을 쓰는 조건을 빼세요."
                    ))
                }
            };
            needed.stock.insert(cell);
        }
        Ok(needed)
    }
}

// ---------------------------------------------------------------------------
// JSON 읽기
// ---------------------------------------------------------------------------

fn read_text<'j>(json: &'j Json<'_>, name: &str) -> Result<&'j str, String> {
    json.get(name)
        .and_then(Json::as_str)
        .ok_or_else(|| format!("{name}에는 글자가 필요합니다."))
}

fn parse_bars(text: &str) -> Result<Json<'_>, String> {
    Json::parse(text).map_err(|error| format!("봉을 읽지 못했습니다: {error}"))
}

fn read_interval(bars: &Json<'_>) -> Result<Interval, String> {
    let interval = bars
        .as_array()
        .and_then(|sets| sets.first())
        .and_then(|set| set.get("interval"))
        .and_then(Json::as_str)
        .unwrap_or_default();
    Interval::parse(interval).ok_or_else(|| {
        format!("봉 길이를 읽지 못했습니다: \"{interval}\". 1m, 60m, 1d, tick처럼 적으세요.")
    })
}

/// 다른 종목의 봉이 섞이면 틀린 값이 조용히 나온다.
fn check_code(set: &Json<'_>, wanted: &str) -> Result<(), String> {
    match set.get_known("code").and_then(Json::as_str) {
        Some(code) if code != wanted => {
            Err(format!("{wanted}의 봉이 필요한데 {code}의 봉이 왔습니다."))
        }
        _ => Ok(()),
    }
}

/// 화면의 봉에 있는 칸.
const CELLS: [(&str, Column); 7] = [
    ("open", Column::Open),
    ("high", Column::High),
    ("low", Column::Low),
    ("close", Column::Close),
    ("volume", Column::Volume),
    ("value", Column::TradedValue),
    ("prev_close", Column::PrevDayClose),
];

/// 화면의 봉을 읽는다. 칸의 이름으로 자리를 찾으므로 순서가 바뀌어도 된다. 전략이 쓰는 칸만 읽는다.
fn read_candles(set: &Json<'_>, needed: &BTreeSet<&str>) -> Result<Vec<Candle>, String> {
    let columns = set
        .get("columns")
        .and_then(Json::as_array)
        .ok_or("봉에 columns가 필요합니다.")?;
    let rows = set
        .get("rows")
        .and_then(Json::as_array)
        .ok_or("봉에 rows가 필요합니다.")?;
    let find = |name: &str| {
        columns
            .iter()
            .position(|column| column.as_str() == Some(name))
            .ok_or_else(|| format!("봉에 {name} 칸이 필요합니다."))
    };
    let time_place = find("t")?;
    let mut places = Vec::new();
    for (name, column) in CELLS {
        if needed.contains(name) {
            places.push((name, column, find(name)?));
        }
    }
    let mut candles = Vec::with_capacity(rows.len());
    for (index, row) in rows.iter().enumerate() {
        let row = row
            .as_array()
            .filter(|row| row.len() == columns.len())
            .ok_or_else(|| at_bar(index, "칸의 수가 columns와 다릅니다.".into()))?;
        let mut candle = Candle {
            close_time: row[time_place]
                .as_integer()
                .ok_or_else(|| at_bar(index, "t에는 Unix 초가 필요합니다.".into()))?,
            ..Candle::default()
        };
        for (name, column, place) in &places {
            let value = read_cell(&row[*place], *column)
                .map_err(|error| at_bar(index, format!("{name}: {error}")))?;
            candle.set(*column, value);
        }
        candles.push(candle);
    }
    Ok(candles)
}

fn read_cell(cell: &Json<'_>, column: Column) -> Result<Option<i64>, String> {
    if matches!(cell, Json::Null) {
        return Ok(None);
    }
    let value = cell
        .as_scaled()
        .ok_or("계산할 수 있는 범위의 수가 필요합니다.")?;
    column.check_number(value)?;
    Ok(Some(value))
}

fn read_position(position: &Json<'_>) -> Result<Holding, String> {
    let shares = position
        .get("shares")
        .and_then(Json::as_integer)
        .filter(|shares| *shares >= 0)
        .ok_or("position.shares에는 0 이상의 정수가 필요합니다.")?;
    let entry_price = match position.get_known("avg_entry_price") {
        Some(price) => Some(
            price
                .as_scaled()
                .ok_or("position.avg_entry_price에는 가격이 필요합니다.")?,
        ),
        None => None,
    };
    Ok(Holding::given(shares, entry_price))
}

fn read_relations(relations: &Json<'_>) -> Result<Vec<RelationSnapshot>, String> {
    let relations = relations
        .as_array()
        .ok_or("relations에는 배열이 필요합니다.")?;
    relations
        .iter()
        .enumerate()
        .map(|(index, relation)| {
            let read = || -> Result<RelationSnapshot, String> {
                Ok(RelationSnapshot {
                    known_at: relation
                        .get("known_at")
                        .and_then(Json::as_integer)
                        .ok_or("known_at에는 Unix 초가 필요합니다.")?,
                    suppliers: read_codes(relation, "suppliers")?,
                    customers: read_codes(relation, "customers")?,
                })
            };
            read().map_err(|error| format!("relations의 {}번째: {error}", index + 1))
        })
        .collect()
}

/// 칸이 없거나 `null`이면 확인하지 못한 것이다. 빈 배열은 관계가 없는 것이다.
fn read_codes(relation: &Json<'_>, name: &str) -> Result<Option<Vec<String>>, String> {
    let Some(codes) = relation.get_known(name) else {
        return Ok(None);
    };
    codes
        .as_array()
        .and_then(|codes| {
            codes
                .iter()
                .map(|code| code.as_str().map(str::to_string))
                .collect()
        })
        .map(Some)
        .ok_or_else(|| format!("{name}에는 종목 코드의 배열이나 null이 필요합니다."))
}

/// 주문 목록에서 이 종목의 체결만 고른다. 체결되지 않은 주문에는 `filled_t`가 없다.
fn read_trades(orders: &Json<'_>, code: &str) -> Result<Vec<TradeRecord>, String> {
    let orders = orders.as_array().ok_or("orders에는 배열이 필요합니다.")?;
    let mut trades = Vec::new();
    for (index, order) in orders.iter().enumerate() {
        let trade = read_trade(order, code).ok_or_else(|| {
            format!(
                "orders의 {}번째에서 code, side, shares, price, filled_t를 읽지 못했습니다.",
                index + 1
            )
        })?;
        trades.extend(trade);
    }
    Ok(trades)
}

/// 다른 종목의 주문과 체결되지 않은 주문은 `Some(None)`이고, 모양이 틀렸으면 `None`이다.
fn read_trade(order: &Json<'_>, code: &str) -> Option<Option<TradeRecord>> {
    let is_ours = order.get("code")?.as_str()? == code;
    let time = order.get("filled_t")?;
    if !is_ours || matches!(time, Json::Null) {
        return Some(None);
    }
    Some(Some(TradeRecord {
        time: time.as_integer()?,
        side: match order.get("side")?.as_str()? {
            "buy" => Side::Buy,
            "sell" => Side::Sell,
            _ => return None,
        },
        shares: order.get("shares")?.as_integer().filter(|it| *it > 0)?,
        price: order.get("price")?.as_scaled().filter(|it| *it > 0)?,
    }))
}

impl Candle {
    fn set(&mut self, column: Column, value: Option<i64>) {
        match column {
            Column::Open => self.open = value,
            Column::High => self.high = value,
            Column::Low => self.low = value,
            Column::Close => self.close = value,
            Column::Volume => self.volume = value,
            Column::TradedValue => self.traded_value = value,
            Column::PrevDayClose => self.prev_day_close = value,
            _ => {}
        }
    }
}

// ---------------------------------------------------------------------------
// 백테스트
// ---------------------------------------------------------------------------

/// 끝난 봉으로 전략을 돌린다(명세 10.4). 답은 명세 10.5의 Report이고, 실패해도 같은 모양이다.
pub fn run(request: &str) -> String {
    let mut writer = JsonWriter::new();
    if let Err(failure) = run_request(request, &mut writer) {
        writer = JsonWriter::new();
        write_failure(&mut writer, &failure);
    }
    writer.into_string()
}

/// `candles`의 칸 이름은 화면의 봉과 조금 다르다.
const CANDLE_CELLS: [(&str, Column); 7] = [
    ("open", Column::Open),
    ("high", Column::High),
    ("low", Column::Low),
    ("close", Column::Close),
    ("volume", Column::Volume),
    ("traded_value", Column::TradedValue),
    ("prev_close", Column::PrevDayClose),
];

fn run_request(request: &str, writer: &mut JsonWriter<'_>) -> Outcome<()> {
    let request =
        Json::parse(request).map_err(|error| format!("요청을 읽지 못했습니다: {error}"))?;
    if request.get("leader").is_some() {
        return Err(Failure::Run(
            "요청에 leader를 넣지 않습니다. 기준 종목은 코드의 on 앞에 leader = \"종목 코드\"로 적으세요.".into(),
        ));
    }
    let compiled = compile(read_text(&request, "source")?)?;
    let plan = Arc::new(Plan::new(compiled.module)?);
    let needed = Needed::find(&plan)?;
    let codes = read_target_codes(&request)?;
    let settings = read_settings(&request, &plan, &codes)?;
    let relations = match request.get_known("relations") {
        Some(relations) => read_relations(relations)?,
        None if needed.relations => {
            return Err(Failure::Run(
                "공급사나 고객사를 쓰는 전략에는 relations가 필요합니다.".into(),
            ))
        }
        None => Vec::new(),
    };

    let (candles, mut leader) = read_run_candles(&request, &plan, &codes)?;
    if !needed.leader.is_empty() && leader.is_none() {
        return Err(Failure::Run(format!(
            "기준 종목 {}의 봉이 candles에 필요합니다.",
            plan.module.leader.as_deref().unwrap_or_default()
        )));
    }
    let leader = leader.get_or_insert_with(Leader::default);
    let mut runner = Runner::new(Arc::clone(&plan), settings, None);
    let mut stocks = Vec::with_capacity(codes.len());
    for code in &codes {
        runner.stock(code);
        let ticker = runner.texts().id(code);
        let interval = Interval::Seconds(plan.bar_seconds());
        let mut assembler = Assembler::new(&plan, ticker, interval);
        if needed.relations {
            assembler.set_relations(code, &relations);
        }
        if let Some(orders) = request.get_known("orders") {
            assembler.set_trades(read_trades(orders, code)?);
        }
        stocks.push((assembler, Progress::default()));
    }
    let mut report = Report::new(Arc::clone(&plan));
    let mut view = View::default();
    for (index, (stock, candle)) in candles.iter().enumerate() {
        let (assembler, progress) = &mut stocks[*stock];
        let bar = assembler
            .build(candle, leader, progress)
            .and_then(|bar| {
                runner.push(*stock, &bar, &mut view)?;
                Ok(bar)
            })
            .map_err(|error| format!("{}의 {}", codes[*stock], at_bar(index, error)))?;
        report.add_bar(*stock, bar.close_time, &mut view.events);
        if let Some(equity) = runner.equity() {
            report.set_equity(bar.close_time, equity);
        }
    }
    for (stock, event) in runner.finish() {
        let time = runner.last_close_time(stock).unwrap_or_default();
        report.add_event(stock, time, event);
    }
    report.write(writer, &runner, Extras::default());
    Ok(())
}

/// 사고팔 종목. 같은 시각의 봉은 여기 적힌 순서대로 사고판다.
fn read_target_codes(request: &Json<'_>) -> Result<Vec<String>, String> {
    let codes = read_codes(request, "codes")?.unwrap_or_default();
    if codes.is_empty() {
        return Err("codes에 사고팔 종목을 하나 이상 넣으세요.".into());
    }
    let distinct = codes.iter().collect::<BTreeSet<_>>();
    if distinct.len() < codes.len() {
        return Err("codes: 같은 종목이 두 번 들어 있습니다.".into());
    }
    Ok(codes)
}

fn read_settings(request: &Json<'_>, plan: &Plan, codes: &[String]) -> Result<Settings, String> {
    let mut settings = Settings::new(plan);
    let cash = request
        .get_known("cash")
        .and_then(Json::as_scaled)
        .filter(|cash| *cash > 0)
        .ok_or("cash에는 0보다 큰 처음 현금(원)이 필요합니다.")?;
    settings.cash = Some(cash);
    let read_percent = |name: &str| match request.get_known(name) {
        None => Ok(0),
        Some(percent) => percent
            .as_scaled()
            .filter(|percent| (0..100 * SCALE).contains(percent))
            .ok_or_else(|| format!("{name}은 0 이상 100 미만이어야 합니다.")),
    };
    settings.costs = Costs {
        fee_pct: read_percent("fee_pct")?,
        tax_pct: read_percent("tax_pct")?,
    };
    settings.draws = request
        .get_known("drawings")
        .and_then(Json::as_bool)
        .unwrap_or(true);
    if let Some(trace) = request.get_known("trace") {
        let stock = read_text(trace, "code").map_err(|error| format!("trace: {error}"))?;
        if !codes.iter().any(|code| code == stock) {
            return Err("trace: codes에 있는 종목이어야 합니다.".into());
        }
        let read_time =
            |name: &str| read_time(trace, name).map_err(|error| format!("trace: {error}"));
        let (from, to) = (read_time("from")?, read_time("to")?);
        if from > to {
            return Err("trace: to는 from과 같거나 뒤여야 합니다.".into());
        }
        settings.trace = Some(TraceRequest {
            stock: stock.into(),
            from,
            to,
        });
    }
    Ok(settings)
}

fn read_time(json: &Json<'_>, name: &str) -> Result<i64, String> {
    read_text(json, name)
        .ok()
        .and_then(parse_rfc3339)
        .ok_or_else(|| {
            format!("{name}에는 2026-12-24T09:01:00+09:00처럼 시간대가 있는 시각이 필요합니다.")
        })
}

type RunCandles = (Vec<(usize, Candle)>, Option<Leader>);

/// 평가 종목의 봉을 시각과 `codes`의 순서로 놓고, 기준 종목의 봉을 따로 모은다.
fn read_run_candles(
    request: &Json<'_>,
    plan: &Plan,
    codes: &[String],
) -> Result<RunCandles, String> {
    let items = request
        .get("candles")
        .and_then(Json::as_array)
        .ok_or("candles에는 봉의 배열이 필요합니다.")?;
    let leader_code = plan.module.leader.as_deref();
    let mut leader = None;
    let mut candles = Vec::new();
    for (index, item) in items.iter().enumerate() {
        let code = read_text(item, "code").map_err(|error| at_bar(index, error))?;
        let stock = codes.iter().position(|known| known == code);
        let is_leader = leader_code == Some(code);
        if stock.is_none() && !is_leader {
            continue;
        }
        let candle = read_run_candle(item, plan).map_err(|error| at_bar(index, error))?;
        if is_leader {
            leader.get_or_insert_with(Leader::default).add(LeaderBar {
                close_time: candle.close_time,
                close: candle.close,
                prev_day_close: candle.prev_day_close,
            });
        }
        if let Some(stock) = stock {
            candles.push((stock, candle));
        }
    }
    // 봉이 없는 종목을 그냥 두면 살 때가 없었던 것처럼 보인다.
    let missing = codes
        .iter()
        .enumerate()
        .filter(|(stock, _)| !candles.iter().any(|(other, _)| other == stock))
        .map(|(_, code)| code.as_str())
        .collect::<Vec<_>>();
    if !missing.is_empty() {
        return Err(format!(
            "이 기간에는 봉이 없는 종목입니다: {}",
            missing.join(", ")
        ));
    }
    candles.sort_by_key(|(stock, candle)| (candle.close_time, *stock));
    let repeated = candles
        .windows(2)
        .find(|pair| (pair[0].0, pair[0].1.close_time) == (pair[1].0, pair[1].1.close_time));
    if let Some([(stock, _), _]) = repeated {
        return Err(format!(
            "{}에 같은 시각의 봉이 두 개 있습니다.",
            codes[*stock]
        ));
    }
    Ok((candles, leader))
}

fn read_run_candle(item: &Json<'_>, plan: &Plan) -> Result<Candle, String> {
    let close_time = read_time(item, "bar_close_time")?;
    let open_time = read_time(item, "time")?;
    if close_time - open_time != plan.bar_seconds() {
        return Err(format!(
            "봉의 길이가 코드의 candle({}m)과 다릅니다.",
            plan.module.minutes
        ));
    }
    let mut candle = Candle {
        close_time,
        ..Candle::default()
    };
    for (name, column) in CANDLE_CELLS {
        let cell = item.get(name).unwrap_or(&Json::Null);
        let value = read_cell(cell, column).map_err(|error| format!("{name}: {error}"))?;
        candle.set(column, value);
    }
    Ok(candle)
}

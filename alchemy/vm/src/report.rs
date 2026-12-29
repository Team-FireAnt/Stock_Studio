//! 전략을 실행한 결과를 화면에 줄 JSON으로 만든다. 모양은 이슈 #72에 있다.

use std::collections::HashMap;
use std::io::Write;

use chrono::{DateTime, FixedOffset, SecondsFormat};
use serde::{ser::Error, Serialize, Serializer};
use serde_json::{Number, Value as JsonValue};

use crate::compiler::Diagnostic;
use crate::engine::{rounded, SCALE};
use crate::event::{Condition, Event};
use crate::module::{Result, Unit, Value};

// ---------------------------------------------------------------------------
// 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
// ---------------------------------------------------------------------------

#[derive(Serialize)]
pub struct Report {
    ok: bool,
    code: Option<String>,
    interval: Option<String>,
    return_pct: Option<Number>,
    trade_count: Option<u64>,
    plots: Vec<Plot>,
    markers: Vec<Marker>,
    hlines: Vec<Hline>,
    signals: Vec<Signal>,
    fills: Vec<Fill>,
    unfilled: Vec<Unfilled>,
    equity: Vec<Equity>,
    trace: Vec<Trace>,
    errors: Vec<ReportError>,
    /// 지금 봉의 종목이 다음 봉을 기다리는 주문. 끝까지 돌린 결과에는 남지 않는다.
    #[serde(skip_serializing_if = "Option::is_none")]
    pending_order: Option<PendingOrder>,
    /// 지금 넣고 있는 봉의 종목.
    #[serde(skip)]
    stock: Option<String>,
    /// 다른 종목의 봉을 넣는 동안 맡아 두는 주문.
    #[serde(skip)]
    waiting_orders: HashMap<Option<String>, PendingOrder>,
    #[serde(skip)]
    sales: Sales,
    #[serde(skip)]
    skips_drawings: bool,
    /// 지금 봉의 마감 시각과 그것을 바꾼 글자. 여러 종목이 같은 시각이면 다시 바꾸지 않는다.
    #[serde(skip)]
    time: (i64, String),
}

impl Report {
    pub fn new() -> Self {
        Self {
            ok: true,
            code: None,
            interval: None,
            return_pct: None,
            trade_count: Some(0),
            plots: Vec::new(),
            markers: Vec::new(),
            hlines: Vec::new(),
            signals: Vec::new(),
            fills: Vec::new(),
            unfilled: Vec::new(),
            equity: Vec::new(),
            trace: Vec::new(),
            errors: Vec::new(),
            pending_order: None,
            stock: None,
            waiting_orders: HashMap::new(),
            sales: Sales::default(),
            skips_drawings: false,
            time: (0, String::new()),
        }
    }

    /// 선, 표식, 기준선을 모으지 않는다. 화면이 그리지 않을 때 결과의 크기와 메모리를 줄인다.
    pub fn skip_drawings(&mut self) {
        self.skips_drawings = true;
    }

    pub fn set_interval(&mut self, minutes: u16) {
        self.interval = Some(format!("{minutes}m"));
    }

    /// 이제부터 넣을 봉의 종목. 시세에 종목 코드가 없으면 `None`이다.
    pub fn set_stock(&mut self, stock: Option<String>) {
        if stock == self.stock {
            return;
        }
        // 종목이 여럿이면 전체를 대표하는 종목 코드가 없다.
        self.code = if self.stock.is_none() {
            stock.clone()
        } else {
            None
        };
        if let Some(order) = self.pending_order.take() {
            self.waiting_orders.insert(self.stock.take(), order);
        }
        self.pending_order = self.waiting_orders.remove(&stock);
        self.stock = stock;
    }

    /// 코드가 틀려서 실행하지 못한 결과.
    pub fn from_compile_error(error: Diagnostic) -> Self {
        Self::from_error(ReportError {
            line: Some(error.line),
            column: Some(error.column),
            code: error.code,
            message: error.message,
        })
    }

    /// 실행하다가 멈춘 결과. 코드의 어느 줄인지 알 수 없어 줄과 칸은 `null`이다.
    pub fn from_run_error(message: String) -> Self {
        Self::from_error(ReportError {
            line: None,
            column: None,
            code: "E_RUN",
            message,
        })
    }

    /// `events`는 한 봉에서 나온 사건 전부여야 한다. 선을 봉 안의 순서로 구분하기 때문이다.
    pub fn add_bar(&mut self, close_time: i64, events: Vec<Event>) -> Result<()> {
        self.set_time(close_time)?;
        let mut plot_index = 0;
        for event in events {
            if self.skips_drawings && event.is_drawing() {
                continue;
            }
            match event {
                Event::Plot {
                    name,
                    value,
                    color,
                    panel,
                    unit,
                } => {
                    let plot = Plot::new(self.stock.clone(), name, color, panel, unit);
                    let point = Point::new(close_time, &value, unit);
                    self.add_point(plot_index, plot, point);
                    plot_index += 1;
                }
                other => self.add_event(other)?,
            }
        }
        Ok(())
    }

    /// 계좌의 평가 금액. 같은 시각에 끝난 봉이 여럿이면 마지막 봉까지 넣은 값만 남긴다.
    pub fn set_equity(&mut self, close_time: i64, value: i128) -> Result<()> {
        let value = to_json_number(rounded(value, 1)?);
        match self.equity.last_mut() {
            Some(last) if last.bar_close_time == close_time => last.value = value,
            _ => self.equity.push(Equity {
                bar_close_time: close_time,
                value,
            }),
        }
        Ok(())
    }

    pub fn to_json(&self) -> Result<String> {
        serde_json::to_string(self).map_err(|error| error.to_string())
    }

    /// 결과가 수백 MB일 수 있어 글자로 다 만들지 않고 바로 적는다.
    pub fn write_json(&self, output: impl Write) -> Result<()> {
        serde_json::to_writer(output, self).map_err(|error| error.to_string())
    }

    /// 지금까지 모은 것을 내보내고 비운다. 수익률과 거래 횟수는 이어서 계산한다.
    pub fn take_json(&mut self) -> Result<String> {
        let text = self.to_json()?;
        self.plots.clear();
        self.markers.clear();
        self.hlines.clear();
        self.signals.clear();
        self.fills.clear();
        self.unfilled.clear();
        self.equity.clear();
        self.trace.clear();
        Ok(text)
    }

    fn set_time(&mut self, unix_seconds: i64) -> Result<()> {
        if self.time.1.is_empty() || self.time.0 != unix_seconds {
            self.time = (unix_seconds, format_seoul_time(unix_seconds)?);
        }
        Ok(())
    }

    fn from_error(error: ReportError) -> Self {
        Self {
            ok: false,
            trade_count: None,
            errors: vec![error],
            ..Self::new()
        }
    }

    /// 이름이 같은 선이 둘이어도 섞이지 않게 이름 대신 그 종목의 몇 번째 선인지로 찾는다.
    fn add_point(&mut self, plot_index: usize, plot: Plot, point: Point) {
        let mut stock_plots = self
            .plots
            .iter_mut()
            .filter(|other| other.code == plot.code);
        match stock_plots.nth(plot_index) {
            Some(existing) => existing.points.push(point),
            None => self.plots.push(Plot {
                points: vec![point],
                ..plot
            }),
        }
    }

    fn add_event(&mut self, event: Event) -> Result<()> {
        let bar_close_time = self.time.1.clone();
        let code = self.stock.clone();
        match event {
            Event::Signal { name } => self.signals.push(Signal {
                code,
                bar_close_time,
                name,
            }),
            Event::Marker {
                label,
                color,
                shape,
                price,
            } => self.markers.push(Marker {
                code,
                bar_close_time,
                label,
                color,
                shape,
                price: price.as_ref().and_then(read_number),
            }),
            Event::Hline {
                value,
                color,
                panel,
                unit,
            } => self.hlines.push(Hline {
                code,
                value: read_number_in(&value, unit),
                color,
                panel,
                unit: name_unit(unit),
            }),
            Event::Intent {
                side,
                shares,
                reason,
                signal_price,
                conditions,
            } => {
                self.pending_order = Some(PendingOrder {
                    side: side.name(),
                    shares,
                    reason,
                    decision: Decision::new(bar_close_time, signal_price, conditions)?,
                });
            }
            Event::Fill {
                side,
                shares,
                price,
                fee,
                tax,
                profit,
                reason,
            } => {
                let income =
                    i128::from(price) * i128::from(shares) - i128::from(fee) - i128::from(tax);
                self.sales.add_fill(&code, shares, income, profit);
                self.return_pct = self.sales.calculate_return_pct()?;
                self.trade_count = Some(self.sales.completed_trades);
                self.fills.push(Fill {
                    code,
                    bar_close_time,
                    side: side.name(),
                    shares,
                    price: to_json_number(price),
                    reason,
                    fee: to_json_number(fee),
                    tax: to_json_number(tax),
                    profit: profit.and_then(to_json_number),
                    decision: self.pending_order.take().map(|order| order.decision),
                });
            }
            Event::Unfilled {
                side,
                shares,
                reason,
            } => self.unfilled.push(Unfilled {
                code,
                bar_close_time,
                side: side.name(),
                shares,
                reason,
                decision: self.pending_order.take().map(|order| order.decision),
            }),
            Event::Trace {
                conditions,
                shares,
                entry,
                return_pct,
            } => self.trace.push(Trace {
                bar_close_time,
                conditions: create_conditions(conditions)?,
                position: Holding {
                    shares,
                    avg_entry_price: entry.and_then(to_json_number),
                    return_pct: read_number_in(&return_pct, Unit::Percent),
                },
            }),
            // 선은 add_bar가 따로 넣는다.
            Event::Plot { .. } => {}
        }
        Ok(())
    }
}

impl Default for Report {
    fn default() -> Self {
        Self::new()
    }
}

// ---------------------------------------------------------------------------
// 도우미: 이 파일 안에서만 쓴다. pub을 붙이지 않는다.
// ---------------------------------------------------------------------------

const PERCENT: i128 = 100;

#[derive(Serialize)]
struct Plot {
    code: Option<String>,
    name: String,
    color: String,
    panel: String,
    unit: &'static str,
    points: Vec<Point>,
}

impl Plot {
    fn new(code: Option<String>, name: String, color: String, panel: String, unit: Unit) -> Self {
        Self {
            code,
            name,
            color,
            panel,
            unit: name_unit(unit),
            points: Vec::new(),
        }
    }
}

#[derive(Serialize)]
struct Point {
    /// 점은 수백만 개일 수 있어 글자 대신 Unix 초로 들고 있다가 적을 때 바꾼다.
    #[serde(serialize_with = "serialize_seoul_time")]
    bar_close_time: i64,
    value: Option<Number>,
}

impl Point {
    fn new(bar_close_time: i64, value: &Value, unit: Unit) -> Self {
        Self {
            bar_close_time,
            value: read_number_in(value, unit),
        }
    }
}

#[derive(Serialize)]
struct Marker {
    code: Option<String>,
    bar_close_time: String,
    label: String,
    color: String,
    shape: String,
    price: Option<Number>,
}

#[derive(Serialize)]
struct Hline {
    code: Option<String>,
    value: Option<Number>,
    color: String,
    panel: String,
    unit: &'static str,
}

#[derive(Serialize)]
struct Signal {
    code: Option<String>,
    bar_close_time: String,
    name: String,
}

#[derive(Serialize)]
struct Fill {
    code: Option<String>,
    bar_close_time: String,
    side: &'static str,
    shares: i64,
    price: Option<Number>,
    reason: &'static str,
    fee: Option<Number>,
    tax: Option<Number>,
    profit: Option<Number>,
    #[serde(flatten)]
    decision: Option<Decision>,
}

#[derive(Serialize)]
struct Unfilled {
    code: Option<String>,
    bar_close_time: String,
    side: &'static str,
    shares: i64,
    reason: &'static str,
    #[serde(flatten)]
    decision: Option<Decision>,
}

/// 봉이 끝난 때의 현금과 보유 주식을 더한 금액.
#[derive(Serialize)]
struct Equity {
    #[serde(serialize_with = "serialize_seoul_time")]
    bar_close_time: i64,
    value: Option<Number>,
}

#[derive(Serialize)]
struct PendingOrder {
    side: &'static str,
    shares: i64,
    reason: &'static str,
    #[serde(flatten)]
    decision: Decision,
}

/// 주문을 낸 시각과 그때의 가격, 조건. 체결은 다음 봉에서 되므로 체결 시각과 다르다.
#[derive(Serialize)]
struct Decision {
    ordered_at: String,
    signal_price: Option<Number>,
    conditions: Vec<ReportCondition>,
}

impl Decision {
    fn new(
        ordered_at: String,
        signal_price: Option<i64>,
        conditions: Vec<Condition>,
    ) -> Result<Self> {
        Ok(Self {
            ordered_at,
            signal_price: signal_price.and_then(to_json_number),
            conditions: create_conditions(conditions)?,
        })
    }
}

/// 봉 하나에서 전략의 조건이 가졌던 값.
#[derive(Serialize)]
struct Trace {
    bar_close_time: String,
    conditions: Vec<ReportCondition>,
    position: Holding,
}

/// 봉이 끝났을 때 가진 주식.
#[derive(Serialize)]
struct Holding {
    shares: i64,
    avg_entry_price: Option<Number>,
    return_pct: Option<Number>,
}

fn create_conditions(conditions: Vec<Condition>) -> Result<Vec<ReportCondition>> {
    conditions.into_iter().map(ReportCondition::new).collect()
}

#[derive(Serialize)]
struct ReportCondition {
    text: String,
    left: JsonValue,
    right: JsonValue,
    unit: &'static str,
    passed: JsonValue,
}

impl ReportCondition {
    fn new(condition: Condition) -> Result<Self> {
        let unit = condition.unit;
        let (left, right) = condition
            .compared
            .unwrap_or((Value::Missing, Value::Missing));
        Ok(Self {
            text: condition.text,
            left: to_json_value(left, unit)?,
            right: to_json_value(right, unit)?,
            unit: name_unit(unit),
            passed: to_json_value(condition.passed, unit)?,
        })
    }
}

/// 전체 수익률과 거래 횟수를 내려고 체결을 모은다. 금액은 VM처럼 백만 배 한 정수다.
#[derive(Default)]
struct Sales {
    held_shares: HashMap<Option<String>, i64>,
    sold_cost: i128,
    profit: i128,
    completed_trades: u64,
}

impl Sales {
    /// `income`은 수수료와 세금을 빼고 받은 돈이다. `profit`은 매도에만 있다.
    fn add_fill(&mut self, code: &Option<String>, shares: i64, income: i128, profit: Option<i64>) {
        let held_shares = self.held_shares.entry(code.clone()).or_default();
        let Some(profit) = profit.map(i128::from) else {
            *held_shares += shares;
            return;
        };
        *held_shares -= shares;
        if *held_shares == 0 {
            self.completed_trades += 1;
        }
        self.sold_cost += income - profit;
        self.profit += profit;
    }

    /// 판 주식의 손익 합계를 그 주식을 산 금액(살 때 낸 수수료 포함)으로 나눈다. 한 번도 안 팔았으면 `None`이다.
    fn calculate_return_pct(&self) -> Result<Option<Number>> {
        if self.sold_cost == 0 {
            return Ok(None);
        }
        let return_pct = rounded(self.profit * PERCENT * SCALE, self.sold_cost)?;
        Ok(to_json_number(return_pct))
    }
}

#[derive(Serialize)]
struct ReportError {
    line: Option<usize>,
    column: Option<usize>,
    #[serde(rename = "type")]
    code: &'static str,
    message: String,
}

fn format_seoul_time(unix_seconds: i64) -> Result<String> {
    const SEOUL_OFFSET_SECONDS: i32 = 9 * 60 * 60;
    let seoul = FixedOffset::east_opt(SEOUL_OFFSET_SECONDS).ok_or("invalid Seoul offset")?;
    let time = DateTime::from_timestamp(unix_seconds, 0)
        .ok_or_else(|| format!("expected Unix seconds but got {unix_seconds}"))?;
    Ok(time
        .with_timezone(&seoul)
        .to_rfc3339_opts(SecondsFormat::Secs, false))
}

fn serialize_seoul_time<S: Serializer>(
    unix_seconds: &i64,
    serializer: S,
) -> std::result::Result<S::Ok, S::Error> {
    let time = format_seoul_time(*unix_seconds).map_err(S::Error::custom)?;
    serializer.serialize_str(&time)
}

fn name_unit(unit: Unit) -> &'static str {
    match unit {
        Unit::Won => "원",
        Unit::Percent => "%",
        Unit::Shares => "주",
        Unit::Plain | Unit::Time => "",
    }
}

fn to_json_value(value: Value, unit: Unit) -> Result<JsonValue> {
    Ok(match value {
        // 시각은 백만 배 하지 않은 Unix 초다.
        Value::Number(seconds) if unit == Unit::Time => format_seoul_time(seconds)?.into(),
        Value::Bool(flag) => flag.into(),
        Value::Text(text) => text.into(),
        number => read_number_in(&number, unit).map_or(JsonValue::Null, JsonValue::Number),
    })
}

/// VM은 3%를 0.03으로 계산한다. 단위를 `%`로 주므로 값도 3으로 바꾼다.
fn read_number_in(value: &Value, unit: Unit) -> Option<Number> {
    match value {
        Value::Number(ratio) if unit == Unit::Percent => {
            let percent = i128::from(*ratio) * PERCENT;
            to_json_number(i64::try_from(percent).ok()?)
        }
        _ => read_number(value),
    }
}

fn read_number(value: &Value) -> Option<Number> {
    match value {
        Value::Number(number) => to_json_number(*number),
        _ => None,
    }
}

/// VM은 수를 백만 배 한 정수로 다룬다. 정수는 `103.0`이 아니라 `103`으로 적는다.
fn to_json_number(scaled: i64) -> Option<Number> {
    let scale = SCALE as i64;
    if scaled % scale == 0 {
        return Some(Number::from(scaled / scale));
    }
    Number::from_f64(scaled as f64 / scale as f64)
}

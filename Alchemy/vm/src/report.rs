//! 실행한 결과를 화면과 서버가 읽는 JSON으로 적는다(명세 10.5, 10.6).
//!
//! 한 해 치 결과도 담을 수 있게 이름과 시각은 번호와 초로 들고 있다가 적을 때 글자로 바꾼다.

use std::mem::size_of;
use std::sync::Arc;

use alchemy_compiler::{write_errors, Diagnostic};
use alchemy_module::fixed::{round_div, SCALE};
use alchemy_module::json::JsonWriter;
use alchemy_module::time::{TimeText, DAY_SECONDS, KST_OFFSET_SECONDS};
use alchemy_module::{Output, StrategyKind, Unit};

use crate::account::Holding;
use crate::events::{Event, Fill, Trace, UnfilledOrder, When};
use crate::orders::{Condition, ConditionSource, Order};
use crate::outcomes::{Outcomes, Tally};
use crate::plan::Plan;
use crate::runner::{Execution, Runner};

/// 체결을 흉내 낸 방법의 이름(명세 7.5). 호가로 체결하는 쪽은 계좌에 있다.
const BAR_MODEL: &str = "bar";

/// 봉마다 생긴 일을 모아 두었다가 한 번에 적는다. 장중에는 줄마다 적고 비운다.
pub struct Report {
    plan: Arc<Plan>,
    /// 종목마다의 선. 자리는 `Runner`의 종목 번호와 같다.
    lines: Vec<Lines>,
    signals: Vec<(usize, i64, usize)>,
    markers: Vec<(usize, i64, usize, Option<i64>)>,
    hlines: Vec<(usize, usize, Option<i64>)>,
    fills: Vec<(usize, Box<Fill>)>,
    unfilled: Vec<(usize, Box<UnfilledOrder>)>,
    equity: Vec<(i64, i128)>,
    trace: Vec<(i64, Box<Trace>)>,
    intents: Vec<(usize, Box<Order>)>,
    cancels: Vec<(usize, Box<Order>)>,
    bytes: usize,
}

/// 종목 하나의 선. `values`는 봉마다 선의 수만큼 이어 적은 것이다.
#[derive(Default)]
struct Lines {
    times: Vec<i64>,
    values: Vec<Option<i64>>,
}

/// 결과에 함께 적을 것. 부르는 곳마다 다르다.
#[derive(Clone, Copy, Default)]
pub struct Extras<'e> {
    /// 조건마다 맞은 봉의 수(`--hits`).
    pub hits: bool,
    /// 신호가 맞은 뒤의 수익률(`--after`).
    pub outcomes: Option<&'e Outcomes>,
    /// 이 종목이 기다리는 주문(명세 10.6).
    pub pending_of: Option<usize>,
    /// 이번 줄의 주문 의도와 취소 요청을 적는다(`--external-fills`).
    pub live: bool,
    /// 이번 봉의 조건. 봉이 아닌 줄의 답에는 없다.
    pub conditions: Option<&'e [Condition]>,
    /// 이 줄만 받지 않은 까닭.
    pub rejected: Option<&'e str>,
}

/// 실행하지 못한 까닭.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Failure {
    /// 코드가 틀렸다.
    Source(Diagnostic),
    /// 입력이 틀렸거나 계산할 수 없었다. 코드의 어느 자리인지는 알 수 없다.
    Run(String),
}

impl From<Diagnostic> for Failure {
    fn from(error: Diagnostic) -> Self {
        Self::Source(error)
    }
}

impl From<String> for Failure {
    fn from(message: String) -> Self {
        Self::Run(message)
    }
}

impl Failure {
    pub fn write(&self, writer: &mut JsonWriter<'_>) {
        let message = match self {
            Self::Source(error) => return write_errors(writer, Some(error)),
            Self::Run(message) => message,
        };
        writer.begin_array();
        writer.begin_object();
        for name in ["line", "column", "end_line", "end_column"] {
            writer.key(name);
            writer.null();
        }
        writer.key("type");
        writer.string("E_RUN");
        writer.key("message");
        writer.string(message);
        writer.end_object();
        writer.end_array();
    }
}

impl Report {
    pub fn new(plan: Arc<Plan>) -> Self {
        Self {
            plan,
            lines: Vec::new(),
            signals: Vec::new(),
            markers: Vec::new(),
            hlines: Vec::new(),
            fills: Vec::new(),
            unfilled: Vec::new(),
            equity: Vec::new(),
            trace: Vec::new(),
            intents: Vec::new(),
            cancels: Vec::new(),
            bytes: 0,
        }
    }

    /// 봉 하나에서 생긴 일을 옮겨 담는다. `time`은 그 봉이 끝난 시각이다.
    pub fn add_bar(&mut self, stock: usize, time: i64, events: &mut Vec<Event>) {
        if self.lines.len() <= stock {
            self.lines.resize_with(stock + 1, Lines::default);
        }
        let count = self.lines[stock].values.len();
        for event in events.drain(..) {
            self.add_event(stock, time, event);
        }
        let lines = &mut self.lines[stock];
        if lines.values.len() > count {
            lines.times.push(time);
        }
    }

    pub fn add_event(&mut self, stock: usize, time: i64, event: Event) {
        self.bytes += event.bytes();
        match event {
            Event::Plot { value, .. } => self.lines[stock].values.push(value),
            Event::Signal { output } => self.signals.push((stock, time, output)),
            Event::Marker { output, price } => self.markers.push((stock, time, output, price)),
            Event::Hline { output, value } => self.hlines.push((stock, output, value)),
            Event::Intent(order) => self.intents.push((stock, order)),
            Event::CancelRequest(order) => self.cancels.push((stock, order)),
            Event::Fill(fill) => self.fills.push((stock, fill)),
            Event::Unfilled(unfilled) => self.unfilled.push((stock, unfilled)),
            Event::Trace(trace) => self.trace.push((time, trace)),
        }
    }

    /// 모아 둔 결과가 차지한 메모리.
    pub fn bytes(&self) -> usize {
        self.bytes
    }

    /// 계좌의 평가 금액. 같은 시각에 끝난 봉이 여럿이면 마지막 것만 남긴다.
    pub fn set_equity(&mut self, time: i64, value: i128) {
        match self.equity.last_mut() {
            Some((last, known)) if *last == time => *known = value,
            _ => {
                self.bytes += size_of::<(i64, i128)>();
                self.equity.push((time, value));
            }
        }
    }

    /// 적은 것을 비운다. 자리는 다시 쓴다.
    pub fn clear(&mut self) {
        for lines in &mut self.lines {
            lines.times.clear();
            lines.values.clear();
        }
        self.signals.clear();
        self.markers.clear();
        self.hlines.clear();
        self.fills.clear();
        self.unfilled.clear();
        self.equity.clear();
        self.trace.clear();
        self.intents.clear();
        self.cancels.clear();
        self.bytes = 0;
    }

    pub fn write(&self, writer: &mut JsonWriter<'_>, runner: &Runner, extras: Extras<'_>) {
        let mut pen = Pen {
            writer,
            time: TimeText::default(),
            plan: &self.plan,
            runner,
        };
        pen.writer.begin_object();
        pen.write_summary();
        self.write_lines(&mut pen);
        pen.list(
            "markers",
            &self.markers,
            |pen, (stock, time, output, price)| {
                if let Output::Marker {
                    label,
                    color,
                    shape,
                    ..
                } = &pen.plan.module.outputs[*output]
                {
                    pen.code(*stock);
                    pen.time("bar_close_time", *time);
                    pen.text("label", label);
                    pen.text("color", color);
                    pen.text("shape", shape);
                    pen.number("price", *price);
                }
            },
        );
        pen.list("hlines", &self.hlines, |pen, (stock, output, value)| {
            if let Output::Hline { node, color, panel } = &pen.plan.module.outputs[*output] {
                let unit = pen.plan.module.unit(*node);
                pen.code(*stock);
                pen.value("value", *value, unit);
                pen.text("color", color);
                pen.text("panel", panel);
                pen.text("unit", unit.text());
            }
        });
        pen.list("signals", &self.signals, |pen, (stock, time, output)| {
            if let Output::Signal { name, .. } = &pen.plan.module.outputs[*output] {
                pen.code(*stock);
                pen.time("bar_close_time", *time);
                pen.text("name", name);
            }
        });
        pen.list("fills", &self.fills, |pen, (stock, fill)| {
            pen.fill(*stock, fill);
        });
        pen.list("unfilled", &self.unfilled, |pen, (stock, unfilled)| {
            pen.unfilled(*stock, unfilled);
        });
        pen.list("equity", &self.equity, |pen, (time, value)| {
            pen.time("bar_close_time", *time);
            pen.money("value", Some(*value));
        });
        pen.list("trace", &self.trace, |pen, (time, trace)| {
            pen.time("bar_close_time", *time);
            pen.conditions(&trace.conditions);
            pen.writer.key("position");
            write_position(
                pen.writer,
                trace.shares,
                trace.entry_price,
                trace.return_ratio,
            );
        });
        pen.writer.key("errors");
        write_errors(pen.writer, None);
        if let Some(order) = extras
            .pending_of
            .and_then(|stock| runner.trading(stock).waiting.as_ref())
        {
            pen.writer.key("pending_order");
            pen.writer.begin_object();
            pen.text("side", order.side.name());
            pen.integer("shares", order.shares);
            pen.text("reason", order.reason.name());
            pen.order_terms(order);
            pen.writer.end_object();
        }
        if extras.live {
            self.write_intents(&mut pen);
        }
        if let Some(conditions) = extras.conditions {
            pen.conditions(conditions);
        }
        if let Some(reason) = extras.rejected {
            pen.text("rejected", reason);
        }
        if extras.hits {
            pen.hits();
        }
        if let Some(outcomes) = extras.outcomes {
            pen.outcomes(outcomes);
        }
        pen.writer.end_object();
    }

    fn write_lines(&self, pen: &mut Pen<'_, '_>) {
        pen.writer.key("plots");
        pen.writer.begin_array();
        let outputs = &pen.plan.module.outputs;
        let plots = outputs
            .iter()
            .filter(|output| matches!(output, Output::Plot { .. }))
            .collect::<Vec<_>>();
        for (stock, lines) in self.lines.iter().enumerate() {
            if lines.times.is_empty() {
                continue;
            }
            for (index, plot) in plots.iter().enumerate() {
                let Output::Plot {
                    name,
                    node,
                    color,
                    panel,
                } = plot
                else {
                    continue;
                };
                let unit = pen.plan.module.unit(*node);
                pen.writer.begin_object();
                pen.code(stock);
                pen.text("name", name);
                pen.text("color", color);
                pen.text("panel", panel);
                pen.text("unit", unit.text());
                pen.writer.key("points");
                pen.writer.begin_array();
                let values = lines.values.iter().skip(index).step_by(plots.len());
                for (time, value) in lines.times.iter().zip(values) {
                    pen.writer.begin_object();
                    pen.time("bar_close_time", *time);
                    pen.value("value", *value, unit);
                    pen.writer.end_object();
                }
                pen.writer.end_array();
                pen.writer.end_object();
            }
        }
        pen.writer.end_array();
    }

    /// 장중 실행의 주문 의도와 취소 요청. 시각은 Unix 초다(docs/interfaces.md 5장).
    fn write_intents(&self, pen: &mut Pen<'_, '_>) {
        pen.list("intents", &self.intents, |pen, (stock, order)| {
            pen.text("order_id", &order.id.to_string());
            pen.code(*stock);
            pen.text("side", order.side.name());
            pen.integer("shares", order.shares);
            pen.text("order_type", order_type(order));
            pen.number("limit_price", order.limit.map(|limit| limit.price));
            pen.optional_integer("expires_t", order.limit.map(|limit| limit.expires_at));
            pen.text("reason", order.reason.name());
            pen.integer("ordered_at", order.ordered_at);
            pen.number("signal_price", order.signal_price);
            pen.conditions(&order.conditions);
        });
        pen.list("cancels", &self.cancels, |pen, (stock, order)| {
            pen.text("order_id", &order.id.to_string());
            pen.code(*stock);
            pen.text("reason", "stop_loss");
        });
    }
}

/// 실행하지 못했을 때의 결과. 같은 모양이고 목록은 모두 비어 있다.
pub fn write_failure(writer: &mut JsonWriter<'_>, failure: &Failure) {
    writer.begin_object();
    writer.key("ok");
    writer.bool(false);
    for name in [
        "kind",
        "code",
        "interval",
        "return_pct",
        "trade_count",
        "fill_model",
        "stop_mode",
    ] {
        writer.key(name);
        writer.null();
    }
    for name in [
        "plots", "markers", "hlines", "signals", "fills", "unfilled", "equity", "trace",
    ] {
        writer.key(name);
        writer.begin_array();
        writer.end_array();
    }
    writer.key("errors");
    failure.write(writer);
    writer.end_object();
}

/// 조건 하나하나와 그때의 값(명세 10.5).
pub fn write_conditions(writer: &mut JsonWriter<'_>, plan: &Plan, conditions: &[Condition]) {
    writer.begin_array();
    for condition in conditions {
        let (text, unit, is_time) = match condition.source {
            ConditionSource::StopLoss => {
                let stop_loss = plan.module.stop_loss.unwrap_or_default();
                let text = format!(
                    "position.return_pct <= -{}%",
                    alchemy_module::fixed::format_decimal(stop_loss.saturating_mul(100))
                );
                (text, Unit::Percent, false)
            }
            ConditionSource::Node(node) => {
                let label = plan.module.labels.get(&node).cloned().unwrap_or_default();
                (label.text, label.unit, label.unit == Unit::Time)
            }
        };
        writer.begin_object();
        writer.key("text");
        writer.string(&text);
        for (name, value) in [("left", condition.left), ("right", condition.right)] {
            writer.key(name);
            if is_time {
                writer.optional_integer(value);
            } else {
                write_value(writer, value, unit);
            }
        }
        writer.key("unit");
        writer.string(unit.text());
        writer.key("passed");
        match condition.passed {
            Some(passed) => writer.bool(passed),
            None => writer.null(),
        }
        writer.end_object();
    }
    writer.end_array();
}

/// 단위에 맞춰 적는다. 3%는 안에서 0.03이므로 100배 해서 3으로 적는다.
pub fn write_value(writer: &mut JsonWriter<'_>, value: Option<i64>, unit: Unit) {
    match (value, unit) {
        (Some(value), Unit::Percent) => writer.optional_scaled(value.checked_mul(100)),
        _ => writer.optional_scaled(value),
    }
}

pub fn write_position(
    writer: &mut JsonWriter<'_>,
    shares: i64,
    entry_price: Option<i64>,
    return_ratio: Option<i64>,
) {
    writer.begin_object();
    writer.key("shares");
    writer.integer(shares);
    writer.key("avg_entry_price");
    writer.optional_scaled(entry_price);
    writer.key("return_pct");
    write_value(writer, return_ratio, Unit::Percent);
    writer.end_object();
}

/// 봉이 끝난 때의 보유.
pub fn write_holding(writer: &mut JsonWriter<'_>, holding: &Holding, close: Option<i64>) {
    write_position(
        writer,
        holding.shares,
        holding.entry_price,
        holding.return_ratio(close).known(),
    );
}

fn order_type(order: &Order) -> &'static str {
    match order.limit {
        Some(_) => "limit",
        None => "market",
    }
}

/// 적는 데 늘 함께 쓰는 것.
struct Pen<'p, 'w> {
    writer: &'p mut JsonWriter<'w>,
    time: TimeText,
    plan: &'p Plan,
    runner: &'p Runner,
}

impl Pen<'_, '_> {
    fn write_summary(&mut self) {
        let module = &self.plan.module;
        self.writer.key("ok");
        self.writer.bool(true);
        self.text("kind", module.kind.name());
        self.writer.key("code");
        // 종목이 여럿이면 전체를 대표하는 종목이 없다.
        let codes = self.runner.codes().take(2).collect::<Vec<_>>();
        match codes[..] {
            [code] if !code.is_empty() => self.writer.string(code),
            _ => self.writer.null(),
        }
        self.text("interval", &format!("{}m", module.minutes));
        let sales = self.runner.sales();
        self.number("return_pct", sales.return_pct());
        self.integer("trade_count", sales.trade_count);
        let settings = self.runner.settings();
        let is_simulated =
            module.kind == StrategyKind::Trade && settings.execution == Execution::Simulated;
        self.writer.key("fill_model");
        self.writer
            .optional_string(is_simulated.then_some(BAR_MODEL));
        self.writer.key("stop_mode");
        self.writer
            .optional_string(module.stop_loss.map(|_| settings.stop_mode.name()));
    }

    fn list<T>(&mut self, name: &str, items: &[T], mut write: impl FnMut(&mut Self, &T)) {
        self.writer.key(name);
        self.writer.begin_array();
        for item in items {
            self.writer.begin_object();
            write(self, item);
            self.writer.end_object();
        }
        self.writer.end_array();
    }

    fn code(&mut self, stock: usize) {
        let code = self.runner.code(stock);
        self.writer.key("code");
        self.writer
            .optional_string((!code.is_empty()).then_some(code));
    }

    fn text(&mut self, name: &str, text: &str) {
        self.writer.key(name);
        self.writer.string(text);
    }

    fn integer(&mut self, name: &str, value: i64) {
        self.writer.key(name);
        self.writer.integer(value);
    }

    fn optional_integer(&mut self, name: &str, value: Option<i64>) {
        self.writer.key(name);
        self.writer.optional_integer(value);
    }

    fn number(&mut self, name: &str, value: Option<i64>) {
        self.writer.key(name);
        self.writer.optional_scaled(value);
    }

    fn value(&mut self, name: &str, value: Option<i64>, unit: Unit) {
        self.writer.key(name);
        write_value(self.writer, value, unit);
    }

    /// 여러 종목의 돈을 더한 값은 한 값의 범위를 넘을 수 있다. 넘으면 원 단위까지만 적는다.
    fn money(&mut self, name: &str, value: Option<i128>) {
        self.writer.key(name);
        match value.map(|value| (i64::try_from(value), value)) {
            None => self.writer.null(),
            Some((Ok(value), _)) => self.writer.scaled(value),
            Some((Err(_), value)) => {
                let won = round_div(value, i128::from(SCALE)).ok();
                self.writer.optional_integer(won);
            }
        }
    }

    fn time(&mut self, name: &str, seconds: i64) {
        self.writer.key(name);
        self.writer.string(self.time.format(seconds));
    }

    fn conditions(&mut self, conditions: &[Condition]) {
        self.writer.key("conditions");
        write_conditions(self.writer, self.plan, conditions);
    }

    fn fill(&mut self, stock: usize, fill: &Fill) {
        self.code(stock);
        self.when(fill.when);
        self.text("side", fill.order.side.name());
        self.integer("shares", fill.shares);
        self.number("price", Some(fill.price));
        self.text("reason", fill.order.reason.name());
        self.money("fee", Some(fill.fee));
        self.money("tax", Some(fill.tax));
        self.money("profit", fill.profit);
        if fill.is_estimated {
            self.writer.key("is_estimated");
            self.writer.bool(true);
        }
        self.order_terms(&fill.order);
    }

    fn unfilled(&mut self, stock: usize, unfilled: &UnfilledOrder) {
        self.code(stock);
        self.when(unfilled.when);
        self.text("side", unfilled.order.side.name());
        self.integer("shares", unfilled.order.remaining());
        self.text("reason", unfilled.cause.text());
        self.text("order_reason", unfilled.order.reason.name());
        if let Some(near) = unfilled.near {
            self.writer.key("near_prices");
            self.writer.begin_array();
            for price in near {
                self.writer.optional_scaled(price);
            }
            self.writer.end_array();
        }
        self.order_terms(&unfilled.order);
    }

    /// 그 일이 든 봉이 끝난 시각. 봉 사이에 일어난 일에는 그 시각을 `at`으로 더 적는다.
    fn when(&mut self, when: When) {
        match when {
            When::Bar(time) => self.time("bar_close_time", time),
            When::Moment(time) => {
                let length = self.plan.bar_seconds();
                // 하루는 한국 시각 0시부터 봉으로 나눈다. 마감과 같은 때의 체결은 다음 봉의 것이다.
                let second = (time + KST_OFFSET_SECONDS).rem_euclid(DAY_SECONDS);
                self.time("bar_close_time", time - second % length + length);
                self.time("at", time);
            }
        }
    }

    /// 주문을 낸 까닭과 조건. 별도 객체로 싸지 않고 항목에 바로 적는다(명세 10.5).
    fn order_terms(&mut self, order: &Order) {
        self.text("order_type", order_type(order));
        self.number("limit_price", order.limit.map(|limit| limit.price));
        self.writer.key("expires_t");
        match order.limit {
            Some(limit) => self.writer.string(self.time.format(limit.expires_at)),
            None => self.writer.null(),
        }
        self.time("ordered_at", order.ordered_at);
        self.number("signal_price", order.signal_price);
        if let Some(trigger) = order.trigger {
            self.writer.key("trigger");
            self.writer.begin_object();
            self.time("at", trigger.time);
            self.number("price", Some(trigger.price));
            self.writer.key("cum_volume");
            self.writer.optional_integer(trigger.cum_volume);
            self.writer.end_object();
        }
        self.conditions(&order.conditions);
    }

    fn outcomes(&mut self, outcomes: &Outcomes) {
        self.writer.key("after_signals");
        self.writer.begin_object();
        self.integer("minutes", outcomes.minutes());
        self.list("signals", outcomes.signals(), |pen, signal| {
            pen.text("name", &signal.name);
            pen.tally(&signal.tally);
            pen.value("median_pct", signal.median(), Unit::Percent);
        });
        self.writer.key("baseline");
        self.writer.begin_object();
        self.tally(outcomes.baseline());
        self.writer.end_object();
        self.writer.end_object();
    }

    fn tally(&mut self, tally: &Tally) {
        self.integer("count", tally.count);
        self.integer("excluded", tally.excluded);
        self.value("mean_pct", tally.mean(), Unit::Percent);
        self.value("rise_pct", tally.rise_ratio(), Unit::Percent);
    }

    fn hits(&mut self) {
        let (bars, hits) = self.runner.hits();
        self.writer.key("condition_hits");
        self.writer.begin_object();
        self.integer("bars", bars);
        self.writer.key("conditions");
        self.writer.begin_array();
        for (node, hits) in self.plan.conditions.iter().zip(hits) {
            self.writer.begin_object();
            let label = self.plan.module.labels.get(node);
            self.text("text", label.map_or("", |label| &label.text));
            self.integer("hits", *hits);
            self.writer.end_object();
        }
        self.writer.end_array();
        self.writer.end_object();
    }
}

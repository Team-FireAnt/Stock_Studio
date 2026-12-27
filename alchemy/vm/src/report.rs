//! 전략 하나를 끝까지 실행한 결과를 화면에 줄 JSON으로 만든다. 모양은 이슈 #72에 있다.

use chrono::{DateTime, FixedOffset, SecondsFormat};
use serde::Serialize;
use serde_json::Number;

use crate::compiler::Diagnostic;
use crate::engine::SCALE;
use crate::event::Event;
use crate::module::{Result, Value};

// ---------------------------------------------------------------------------
// 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
// ---------------------------------------------------------------------------

#[derive(Serialize)]
pub struct Report {
    ok: bool,
    lines: Vec<Line>,
    markers: Vec<Marker>,
    hlines: Vec<Hline>,
    signals: Vec<Signal>,
    fills: Vec<Fill>,
    unfilled: Vec<Unfilled>,
    errors: Vec<ReportError>,
}

impl Report {
    pub fn new() -> Self {
        Self {
            ok: true,
            lines: Vec::new(),
            markers: Vec::new(),
            hlines: Vec::new(),
            signals: Vec::new(),
            fills: Vec::new(),
            unfilled: Vec::new(),
            errors: Vec::new(),
        }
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
        let time = format_seoul_time(close_time)?;
        let mut line_index = 0;
        for event in events {
            match event {
                Event::Plot {
                    name,
                    value,
                    color,
                    panel,
                } => {
                    let line = Line::new(name, color, panel);
                    self.add_point(line_index, line, Point::new(&time, &value));
                    line_index += 1;
                }
                other => self.add_event(&time, other),
            }
        }
        Ok(())
    }

    pub fn to_json(&self) -> Result<String> {
        serde_json::to_string(self).map_err(|error| error.to_string())
    }

    fn from_error(error: ReportError) -> Self {
        Self {
            ok: false,
            errors: vec![error],
            ..Self::new()
        }
    }

    /// 이름이 같은 선이 둘이어도 섞이지 않게 이름 대신 순서로 찾는다.
    fn add_point(&mut self, line_index: usize, line: Line, point: Point) {
        if line_index == self.lines.len() {
            self.lines.push(line);
        }
        self.lines[line_index].points.push(point);
    }

    fn add_event(&mut self, time: &str, event: Event) {
        let bar_close_time = time.to_string();
        match event {
            Event::Signal { name } => self.signals.push(Signal {
                bar_close_time,
                name,
            }),
            Event::Marker {
                label,
                color,
                shape,
                price,
            } => self.markers.push(Marker {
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
            } => self.hlines.push(Hline {
                value: read_number(&value),
                color,
                panel,
            }),
            Event::Fill {
                side,
                shares,
                price,
                profit,
                reason,
            } => self.fills.push(Fill {
                bar_close_time,
                side: side.name(),
                shares,
                price: to_json_number(price),
                reason,
                profit: profit.and_then(to_json_number),
            }),
            Event::Unfilled {
                side,
                shares,
                reason,
            } => self.unfilled.push(Unfilled {
                bar_close_time,
                side: side.name(),
                shares,
                reason,
            }),
            // 선은 add_bar가 따로 넣는다. 주문은 체결되거나 안 된 결과만 화면에 준다.
            Event::Plot { .. } | Event::Intent { .. } => {}
        }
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

#[derive(Serialize)]
struct Line {
    name: String,
    color: String,
    panel: String,
    points: Vec<Point>,
}

impl Line {
    fn new(name: String, color: String, panel: String) -> Self {
        Self {
            name,
            color,
            panel,
            points: Vec::new(),
        }
    }
}

#[derive(Serialize)]
struct Point {
    bar_close_time: String,
    value: Option<Number>,
}

impl Point {
    fn new(bar_close_time: &str, value: &Value) -> Self {
        Self {
            bar_close_time: bar_close_time.into(),
            value: read_number(value),
        }
    }
}

#[derive(Serialize)]
struct Marker {
    bar_close_time: String,
    label: String,
    color: String,
    shape: String,
    price: Option<Number>,
}

#[derive(Serialize)]
struct Hline {
    value: Option<Number>,
    color: String,
    panel: String,
}

#[derive(Serialize)]
struct Signal {
    bar_close_time: String,
    name: String,
}

#[derive(Serialize)]
struct Fill {
    bar_close_time: String,
    side: &'static str,
    shares: i64,
    price: Option<Number>,
    reason: &'static str,
    profit: Option<Number>,
}

#[derive(Serialize)]
struct Unfilled {
    bar_close_time: String,
    side: &'static str,
    shares: i64,
    reason: &'static str,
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

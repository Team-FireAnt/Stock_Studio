//! 사건을 탭으로 나눈 줄로 적는다. 시험과 눈으로 보는 데 쓴다. 화면과 서버는 JSON을 읽는다.
//!
//! `봉 번호, 마감 시각(Unix 초), 사건의 종류, 사건마다의 값` 순서이고, 모르는 값은 `null`이다.

use std::fmt::{self, Write};

use alchemy_module::fixed::format_decimal;
use alchemy_module::Output;
use alchemy_vm::events::Event;
use alchemy_vm::plan::Plan;

pub fn write_event(
    text: &mut String,
    plan: &Plan,
    number: usize,
    time: i64,
    event: &Event,
) -> fmt::Result {
    write!(text, "{number}\t{time}\t")?;
    match event {
        Event::Signal { output } => {
            if let Output::Signal { name, .. } = &plan.module.outputs[*output] {
                write!(text, "signal\t{name}")?;
            }
        }
        Event::Plot { output, value } => {
            if let Output::Plot {
                name, color, panel, ..
            } = &plan.module.outputs[*output]
            {
                write!(text, "plot\t{name}\t{}", show(*value))?;
                if !color.is_empty() || !panel.is_empty() {
                    write!(text, "\t{color}\t{panel}")?;
                }
            }
        }
        Event::Marker {
            output,
            price: value,
        } => {
            if let Output::Marker {
                label,
                color,
                shape,
                price,
                ..
            } = &plan.module.outputs[*output]
            {
                write!(text, "marker\t{label}\t{color}\t{shape}")?;
                if price.is_some() {
                    write!(text, "\t{}", show(*value))?;
                }
            }
        }
        Event::Hline { output, value } => {
            if let Output::Hline { color, panel, .. } = &plan.module.outputs[*output] {
                write!(text, "hline\t{}\t{color}\t{panel}", show(*value))?;
            }
        }
        Event::Intent(order) => {
            let (side, reason) = (order.side.name(), order.reason.name());
            write!(text, "intent\t{side}\t{}\t{reason}", order.shares)?;
            if let Some(limit) = order.limit {
                write!(text, "\tlimit\t{}", format_decimal(limit.price))?;
            }
        }
        Event::Fill(fill) => {
            let (side, price) = (fill.order.side.name(), format_decimal(fill.price));
            write!(text, "fill\t{side}\t{}\t{price}", fill.shares)?;
            if let Some(profit) = fill.profit {
                write!(text, "\t{}", show(i64::try_from(profit).ok()))?;
            }
        }
        Event::Unfilled(unfilled) => {
            let (order, reason) = (&unfilled.order, unfilled.cause.text());
            write!(
                text,
                "unfilled\t{}\t{}\t{reason}",
                order.side.name(),
                order.remaining()
            )?;
        }
        Event::CancelRequest(order) => write!(text, "cancel\t{}", order.id)?,
        Event::Trace(trace) => write!(text, "trace\t{}", trace.shares)?,
    }
    text.push('\n');
    Ok(())
}

fn show(value: Option<i64>) -> String {
    value.map_or_else(|| "null".into(), format_decimal)
}

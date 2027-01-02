//! 켜 둔 채로 한 줄을 받을 때마다 결과 한 줄을 적는다(명세 10.6, 접점 5장).
//!
//! 봉은 TSV 줄이고 `{`로 시작하는 줄은 봉 사이에 오는 소식이다. 줄마다 답이 꼭 한 줄 있다.

use std::collections::HashSet;
use std::io::{self, BufRead, Write};
use std::sync::Arc;

use alchemy_module::json::{Json, JsonWriter};
use alchemy_module::time::is_valid;
use alchemy_module::StrategyKind;
use alchemy_vm::account::Holding;
use alchemy_vm::bar::Column;
use alchemy_vm::orders::Condition;
use alchemy_vm::plan::Plan;
use alchemy_vm::report::{Extras, Failure, Report};
use alchemy_vm::runner::{Handled, OrderUpdate, Runner, Trade, View};
use alchemy_vm::turn::explain_condition;

use super::arguments::Arguments;
use super::table::{RowError, Table, TableOptions};
use super::{at_bar, trim_line, Relations};

pub fn run(arguments: &Arguments, plan: Plan) -> Result<(), Failure> {
    let is_external = arguments.is_external();
    if is_external && plan.module.kind == StrategyKind::Chart {
        return Err(Failure::Run(
            "차트 전략은 주문을 내지 않습니다. 매매 전략만 --external-fills로 켤 수 있습니다."
                .into(),
        ));
    }
    let plan = Arc::new(plan);
    let mut stream = Stream {
        arguments,
        runner: Runner::new(Arc::clone(&plan), arguments.settings(&plan), None),
        relations: Relations::new(arguments, &plan),
        report: Report::new(Arc::clone(&plan)),
        view: View::default(),
        is_external,
        seen_fills: HashSet::new(),
        plan,
    };
    let mut input = io::stdin().lock();
    let mut line = Vec::new();
    let mut table = None;
    let mut row = 0;
    loop {
        line.clear();
        let count = input
            .read_until(b'\n', &mut line)
            .map_err(|error| format!("입력을 읽지 못했습니다: {error}"))?;
        if count == 0 {
            return stream.finish();
        }
        row += 1;
        let line = trim_line(&line);
        match &mut table {
            None => {
                let options = TableOptions {
                    allows_many_stocks: arguments.allows_many_stocks(),
                    needs_code: arguments.allows_many_stocks(),
                    needs_prices: false,
                    asks_graph: stream.relations.asks_graph(),
                };
                table = Some(Table::new(line, &stream.plan, &mut stream.runner, options)?);
                // 봉을 받기 전에 전략과 열 이름이 맞았다고 알린다.
                stream.answer(Extras::default())?;
            }
            Some(table) if line.starts_with(b"{") => {
                let (stock, handled) = stream
                    .take_message(table, line)
                    .map_err(|error| format!("입력 {row}행: {error}"))?;
                stream.answer(Extras {
                    pending_of: stock,
                    rejected: match handled {
                        Handled::Done => None,
                        Handled::Rejected(reason) => Some(reason),
                    },
                    ..Extras::default()
                })?;
            }
            Some(table) => stream.take_bar(table, line, row)?,
        }
    }
}

struct Stream<'a> {
    arguments: &'a Arguments,
    plan: Arc<Plan>,
    runner: Runner,
    relations: Relations,
    report: Report,
    view: View,
    is_external: bool,
    /// 이미 반영한 체결의 번호. 다시 와도 두 번 세지 않는다.
    seen_fills: HashSet<(i64, String)>,
}

impl Stream<'_> {
    fn take_bar(&mut self, table: &mut Table, line: &[u8], row: usize) -> Result<(), Failure> {
        let (stock, mut bar) = match table.read(line, &mut self.runner) {
            Ok(read) => read,
            // 다시 이어진 연결이 지난 봉을 또 보낼 수 있다. 켜 둔 매매 전략은 그 때문에 꺼지지 않는다.
            Err(RowError::Late(reason)) if self.is_external => {
                return self.answer(Extras {
                    rejected: Some(&reason),
                    conditions: Some(&[]),
                    ..Extras::default()
                });
            }
            Err(error) => {
                return Err(Failure::Run(format!(
                    "입력 {row}행: {}",
                    error.into_message()
                )))
            }
        };
        self.relations.fill(&mut bar, self.runner.code(stock))?;
        self.runner
            .push(stock, &bar, &mut self.view)
            .map_err(|error| at_bar(&self.runner, stock, &bar, row, &error))?;
        self.report
            .add_bar(stock, bar.close_time, &mut self.view.events);
        if let Some(equity) = self.runner.equity() {
            self.report.set_equity(bar.close_time, equity);
        }
        self.arguments
            .check_memory(self.runner.bytes() + self.report.bytes())
            .map_err(|error| at_bar(&self.runner, stock, &bar, row, &error))?;
        let conditions = match self.is_external {
            true => self.explain(),
            false => Vec::new(),
        };
        self.answer(Extras {
            pending_of: Some(stock),
            conditions: self.is_external.then_some(&conditions),
            ..Extras::default()
        })
    }

    /// 방금 넣은 봉에서 조건마다 맞았는지.
    fn explain(&self) -> Vec<Condition> {
        let nodes = self.plan.conditions.iter();
        nodes
            .map(|node| explain_condition(&self.plan, &self.view.cells, *node))
            .collect()
    }

    /// 봉 사이에 온 소식. 어느 종목의 것이고 받았는지를 돌려준다.
    fn take_message(
        &mut self,
        table: &mut Table,
        line: &[u8],
    ) -> Result<(Option<usize>, Handled), String> {
        let text = std::str::from_utf8(line).map_err(|_| "UTF-8이 아닙니다.")?;
        let message = Json::parse(text)?;
        let kind = message.get("type").and_then(Json::as_str);
        self.view.events.clear();
        let (stock, time, handled) = match kind {
            Some("tick") => {
                let trade = Trade {
                    time: read_time(&message)?,
                    price: read_price(&message, "price")?,
                    cum_volume: message.get_known("cum_volume").and_then(Json::as_integer),
                };
                let stock = self.find_stock(&message)?;
                let handled = self.runner.push_trade(stock, &trade, &mut self.view);
                (stock, trade.time, handled)
            }
            Some("forming") if self.is_external => return self.take_forming(table, &message),
            Some("order") if self.is_external => {
                let time = read_time(&message)?;
                let order_id = message
                    .get("order_id")
                    .and_then(Json::as_str)
                    .and_then(|id| id.parse().ok())
                    .ok_or("order_id에는 intents에서 받은 번호가 필요합니다.")?;
                let update = read_update(&message)?;
                let Some(stock) = self.runner.find_order(order_id) else {
                    let reason =
                        "기다리는 주문 가운데 이 번호가 없습니다. 이미 끝난 주문일 수 있습니다.";
                    return Ok((None, Handled::Rejected(reason)));
                };
                let fill = message
                    .get_known("fill_id")
                    .and_then(Json::as_str)
                    .map(|fill_id| (order_id, fill_id.to_owned()));
                if fill
                    .as_ref()
                    .is_some_and(|fill| self.seen_fills.contains(fill))
                {
                    return Ok((Some(stock), Handled::Rejected("이미 반영한 체결입니다.")));
                }
                let handled = self.runner.apply(order_id, &update, time, &mut self.view);
                // 받지 않은 체결의 번호는 기억하지 않는다. 고쳐서 다시 보낼 수 있어야 한다.
                if matches!(handled, Handled::Done) {
                    self.seen_fills.extend(fill);
                }
                (stock, time, handled)
            }
            Some("position") if self.is_external => {
                let stock = self.find_stock(&message)?;
                let shares = message
                    .get("shares")
                    .and_then(Json::as_integer)
                    .filter(|shares| *shares >= 0)
                    .ok_or("shares에는 0 이상의 정수가 필요합니다.")?;
                let entry_price = match shares {
                    0 => None,
                    _ => Some(read_price(&message, "avg_entry_price")?),
                };
                self.runner
                    .set_holding(stock, Holding::given(shares, entry_price));
                return Ok((Some(stock), Handled::Done));
            }
            Some("order" | "position" | "forming") => {
                return Err(
                    "체결, 보유, 만들어지는 봉은 --external-fills로 켰을 때만 넣을 수 있습니다."
                        .into(),
                )
            }
            _ => {
                return Err("type은 order, tick, position, forming 가운데 하나여야 합니다.".into())
            }
        };
        self.report.add_bar(stock, time, &mut self.view.events);
        Ok((Some(stock), handled))
    }

    /// 만들어지는 봉으로 사고팔지 판단한다. `row`는 첫 줄의 열 이름에 맞춘 봉 한 줄이다.
    fn take_forming(
        &mut self,
        table: &mut Table,
        message: &Json<'_>,
    ) -> Result<(Option<usize>, Handled), String> {
        if self.relations.asks_graph() {
            let reason = "--graph로는 만들어지는 봉을 판단할 수 없습니다. 관계를 열로 넣으세요.";
            return Ok((None, Handled::Rejected(reason)));
        }
        let time = read_time(message)?;
        let row = message
            .get("row")
            .and_then(Json::as_str)
            .ok_or("row에는 만들어지는 봉 한 줄이 필요합니다.")?;
        let read = table
            .read_forming(row.as_bytes(), &mut self.runner)
            .map_err(RowError::into_message)?;
        let Some((stock, bar)) = read else {
            let reason = "끝난 봉을 아직 하나도 받지 않은 종목입니다.";
            return Ok((None, Handled::Rejected(reason)));
        };
        let handled = self
            .runner
            .push_forming(stock, &bar, time, &mut self.view)?;
        self.report.add_bar(stock, time, &mut self.view.events);
        Ok((Some(stock), handled))
    }

    fn find_stock(&mut self, message: &Json<'_>) -> Result<usize, String> {
        let code = message
            .get("code")
            .and_then(Json::as_str)
            .filter(|code| !code.is_empty())
            .ok_or("code에는 종목 코드가 필요합니다.")?;
        Ok(self.runner.stock(code))
    }

    /// 새로 생긴 것만 적고 비운다. 받는 프로그램이 기다리지 않게 바로 내보낸다.
    fn answer(&mut self, extras: Extras<'_>) -> Result<(), Failure> {
        let mut writer = JsonWriter::new();
        let extras = Extras {
            live: self.is_external,
            ..extras
        };
        self.report.write(&mut writer, &self.runner, extras);
        self.report.clear();
        writer.end_line();
        write_out(&writer.into_string()).map_err(Failure::Run)
    }

    /// 입력이 닫혔다. 기다리던 주문이 있던 종목마다 한 줄씩 더 적는다.
    fn finish(mut self) -> Result<(), Failure> {
        for (stock, event) in self.runner.finish() {
            let time = self.runner.last_close_time(stock).unwrap_or_default();
            self.report.add_bar(stock, time, &mut vec![event]);
            self.answer(Extras::default())?;
        }
        Ok(())
    }
}

pub fn write_out(line: &str) -> Result<(), String> {
    let mut output = io::stdout().lock();
    output
        .write_all(line.as_bytes())
        .and_then(|()| output.flush())
        .map_err(|error| format!("결과를 적지 못했습니다: {error}"))
}

fn read_time(message: &Json<'_>) -> Result<i64, String> {
    message
        .get("t")
        .and_then(Json::as_integer)
        .filter(|time| is_valid(*time))
        .ok_or_else(|| "t에는 Unix 초가 필요합니다.".into())
}

fn read_price(message: &Json<'_>, name: &str) -> Result<i64, String> {
    message
        .get(name)
        .and_then(Json::as_scaled)
        .filter(|price| Column::Close.check_number(*price).is_ok())
        .ok_or_else(|| format!("{name}에는 0보다 큰 가격이 필요합니다."))
}

fn read_update(message: &Json<'_>) -> Result<OrderUpdate, String> {
    match message.get("status").and_then(Json::as_str) {
        Some("filled") => {
            let read_cost = |name: &str| match message.get_known(name) {
                None => Ok(0),
                Some(cost) => cost
                    .as_scaled()
                    .filter(|cost| *cost >= 0)
                    .ok_or_else(|| format!("{name}에는 0 이상의 금액이 필요합니다.")),
            };
            Ok(OrderUpdate::Filled {
                shares: message
                    .get("shares")
                    .and_then(Json::as_integer)
                    .ok_or("shares에는 이번에 체결된 수량이 필요합니다.")?,
                price: read_price(message, "price")?,
                fee: read_cost("fee")?,
                tax: read_cost("tax")?,
            })
        }
        Some("closed") => Ok(OrderUpdate::Closed {
            reason: message
                .get_known("reason")
                .and_then(Json::as_str)
                .unwrap_or("closed")
                .into(),
        }),
        _ => Err("status는 filled 또는 closed여야 합니다.".into()),
    }
}

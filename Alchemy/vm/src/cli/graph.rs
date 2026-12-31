//! 관계 서버에 기준 종목의 공급사와 고객사를 묻는다(명세 9.1, 10.3, 접점 6장).
//!
//! `SUPPLIERS 코드 시각`이나 `CUSTOMERS 코드 시각`을 한 줄 보내면 `["990010"]`, `[]`, `null`이 한 줄로 온다.

use std::collections::HashSet;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::time::Duration;

use alchemy_module::Field;
use alchemy_vm::bar::{pack_relation, Bar, Column};
use alchemy_vm::plan::Plan;

use super::table::parse_codes;

/// 답이 늦으면 다음 봉까지 밀린다. 연결하고 읽고 쓰는 데 각각 이만큼만 기다린다.
const TIMEOUT: Duration = Duration::from_secs(1);
/// 한 줄이 이보다 길면 우리가 묻는 서버가 아니다.
const LONGEST_ANSWER: u64 = 1 << 20;

pub struct Graph {
    address: String,
    /// 처음 물을 때 연결한다. 실패하면 버리고 다음에 물을 때 다시 연결한다.
    link: Option<BufReader<TcpStream>>,
    asked: Vec<Asked>,
    /// 장중에는 서버가 답하지 않아도 손절해야 하므로 멈추지 않고 모름으로 둔다.
    is_live: bool,
    failed_at: Option<i64>,
    is_failing: bool,
}

/// 한 가지 관계. 같은 시각의 봉이 여럿이면 한 번만 묻는다.
struct Asked {
    column: Column,
    command: &'static str,
    answer: Option<(i64, Option<HashSet<String>>)>,
}

impl Graph {
    pub fn new(address: &str, plan: &Plan, is_live: bool) -> Self {
        let fields = plan.module.fields();
        let asked = [
            (Field::LeaderSuppliers, Column::LeaderSuppliers, "SUPPLIERS"),
            (Field::LeaderCustomers, Column::LeaderCustomers, "CUSTOMERS"),
        ];
        Self {
            address: address.into(),
            link: None,
            asked: asked
                .into_iter()
                .filter(|(field, ..)| fields.contains(field))
                .map(|(_, column, command)| Asked {
                    column,
                    command,
                    answer: None,
                })
                .collect(),
            is_live,
            failed_at: None,
            is_failing: false,
        }
    }

    /// 봉이 끝난 때까지 알려진 관계를 봉에 넣는다.
    pub fn fill(&mut self, bar: &mut Bar, leader: &str, stock: &str) -> Result<(), String> {
        for index in 0..self.asked.len() {
            let codes = self.find_codes(index, leader, bar.close_time)?;
            let packed =
                codes.map(|codes| pack_relation(codes.iter().map(String::as_str), Some(stock)));
            bar.set(self.asked[index].column, packed);
        }
        Ok(())
    }

    fn find_codes(
        &mut self,
        index: usize,
        leader: &str,
        time: i64,
    ) -> Result<Option<&HashSet<String>>, String> {
        let is_known = matches!(&self.asked[index].answer, Some((asked, _)) if *asked == time);
        // 한 번 실패한 시각에는 다시 묻지 않는다. 종목마다 기다리면 손절이 늦어진다.
        if !is_known && self.failed_at != Some(time) {
            let command = self.asked[index].command;
            match self.ask(command, leader, time) {
                Ok(codes) => {
                    self.asked[index].answer = Some((time, codes));
                    self.is_failing = false;
                }
                Err(error) => {
                    let message = format!("관계 서버에서 답을 받지 못했습니다: {error}");
                    if !self.is_live {
                        // 지난 봉에서 모름으로 넘어가면 안 산 까닭이 전략인지 서버인지 알 수 없다.
                        return Err(message);
                    }
                    if !self.is_failing {
                        eprintln!("{message} 답이 올 때까지 관계를 모르는 것으로 봅니다.");
                    }
                    self.is_failing = true;
                    self.failed_at = Some(time);
                }
            }
        }
        Ok(match &self.asked[index].answer {
            Some((asked, codes)) if *asked == time => codes.as_ref(),
            _ => None,
        })
    }

    fn ask(
        &mut self,
        command: &str,
        leader: &str,
        time: i64,
    ) -> Result<Option<HashSet<String>>, String> {
        // 늦게 온 답을 다음 물음의 답으로 읽지 않게, 성공한 연결만 다시 넣어 둔다.
        let mut link = match self.link.take() {
            Some(link) => link,
            None => self.connect()?,
        };
        let mut answer = Vec::new();
        link.get_mut()
            .write_all(format!("{command} {leader} {time}\n").as_bytes())
            .and_then(|()| {
                link.by_ref()
                    .take(LONGEST_ANSWER)
                    .read_until(b'\n', &mut answer)
            })
            .map_err(|error| error.to_string())?;
        if answer.pop() != Some(b'\n') {
            return Err("연결이 끊겼습니다.".into());
        }
        let codes = parse_codes(answer.trim_ascii_end()).ok_or_else(|| {
            let answer = String::from_utf8_lossy(&answer);
            format!(
                "뜻을 알 수 없는 답입니다: {}",
                answer.chars().take(100).collect::<String>()
            )
        })?;
        self.link = Some(link);
        Ok(codes)
    }

    fn connect(&self) -> Result<BufReader<TcpStream>, String> {
        let addresses = self
            .address
            .to_socket_addrs()
            .map_err(|error| format!("관계 서버의 주소는 127.0.0.1:18301처럼 적으세요. {error}"))?;
        let mut problem = "주소를 찾지 못했습니다.".to_string();
        for address in addresses {
            let link = TcpStream::connect_timeout(&address, TIMEOUT).and_then(|link| {
                link.set_read_timeout(Some(TIMEOUT))?;
                link.set_write_timeout(Some(TIMEOUT))?;
                link.set_nodelay(true)?;
                Ok(link)
            });
            match link {
                Ok(link) => return Ok(BufReader::new(link)),
                Err(error) => problem = error.to_string(),
            }
        }
        Err(problem)
    }
}

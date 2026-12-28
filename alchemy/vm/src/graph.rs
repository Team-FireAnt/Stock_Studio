//! 그래프 서버에 기준 종목의 공급사와 고객사를 묻는다. 묻는 모양은 이슈 #94에서 정했다.

use std::time::Duration;

use redis::{Client, Connection, RedisResult};

use crate::module::{Result, Value};

/// 답이 늦으면 다음 봉까지 밀리므로 오래 기다리지 않는다.
const TIMEOUT: Duration = Duration::from_secs(1);

// ---------------------------------------------------------------------------
// 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
// ---------------------------------------------------------------------------

pub struct GraphServer {
    client: Client,
    /// 처음 물을 때 연결한다. 실패하면 버리고 다음에 물을 때 다시 연결한다.
    connection: Option<Connection>,
}

impl GraphServer {
    /// 주소는 `redis://127.0.0.1:6379` 모양이다. 아직 연결하지는 않는다.
    pub fn new(address: &str) -> Result<Self> {
        let client = Client::open(address)
            .map_err(|_| "그래프 서버 주소는 redis://127.0.0.1:6379처럼 적으세요.")?;
        Ok(Self {
            client,
            connection: None,
        })
    }

    /// `time`에 이미 알려진 관계만 찾는다. 서버가 모른다고 답하면 값없음이고, 답을 못 받으면 에러다.
    pub fn find_stocks(&mut self, field: &str, leader: &str, time: i64) -> Result<Value> {
        let command = match field {
            "leader.suppliers" => "SUPPLIERS",
            "leader.customers" => "CUSTOMERS",
            _ => return Err(format!("그래프 서버에 물을 수 없는 이름: {field}")),
        };
        self.ask(command, leader, time)
            .map(Value::stock_set)
            .map_err(|error| format!("그래프 서버에서 {field}를 받지 못했습니다: {error}"))
    }
}

// ---------------------------------------------------------------------------
// 도우미
// ---------------------------------------------------------------------------

impl GraphServer {
    fn ask(&mut self, command: &str, leader: &str, time: i64) -> RedisResult<Option<Vec<String>>> {
        // 늦게 온 답을 다음 질문의 답으로 읽지 않게, 성공한 연결만 다시 넣어 둔다.
        let mut connection = match self.connection.take() {
            Some(connection) => connection,
            None => self.connect()?,
        };
        let codes = redis::cmd(command)
            .arg(leader)
            .arg(time)
            .query(&mut connection)?;
        self.connection = Some(connection);
        Ok(codes)
    }

    fn connect(&self) -> RedisResult<Connection> {
        let connection = self.client.get_connection_with_timeout(TIMEOUT)?;
        connection.set_read_timeout(Some(TIMEOUT))?;
        connection.set_write_timeout(Some(TIMEOUT))?;
        Ok(connection)
    }
}

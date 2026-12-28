//! 관계가 바뀌었다는 DB의 신호를 기다렸다가 메모리의 그래프를 바꾼다.
//!
//! 끊긴 동안 나온 신호는 다시 오지 않는다. 그래서 연결할 때마다 신호 받기를
//! **먼저** 켜고, 그다음에 전부 읽는다. 순서가 반대면 읽는 사이에 바뀐 것을
//! 놓친다. DB와 끊기거나 읽지 못하면 옛 그래프를 그대로 둔다.

use std::thread;
use std::time::{Duration, Instant};

use postgres::fallible_iterator::FallibleIterator;
use postgres::{Client, Config, NoTls};

use crate::graph::Graph;
use crate::live_graph::LiveGraph;
use crate::store::{describe, read_graph};

// ---------------------------------------------------------------------------
// 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
// ---------------------------------------------------------------------------

pub struct Watcher {
    config: Config,
    client: Client,
}

impl Watcher {
    /// 처음 켤 때 읽지 못하면 실패한다. 빈 그래프로 "없음"이라고 답하지 않는다.
    pub fn start(url: &str) -> Result<(Self, Graph), String> {
        let config = create_config(url)?;
        let (client, graph) = connect(&config)?;
        Ok((Self { config, client }, graph))
    }

    /// 끝나지 않는다. 따로 스레드를 만들어 부른다.
    pub fn run(mut self, live: &LiveGraph) {
        loop {
            let error = self.follow_changes(live);
            eprintln!("error: {error}. 옛 관계로 답하면서 다시 연결함");
            self.client = self.reconnect(live);
            eprintln!("DB에 다시 연결함");
        }
    }

    /// 신호가 올 때마다 그래프를 바꾼다. 더 할 수 없게 된 이유를 돌려준다.
    fn follow_changes(&mut self, live: &LiveGraph) -> String {
        loop {
            let updated =
                wait_for_change(&mut self.client).and_then(|()| read_and_report(&mut self.client));
            match updated {
                Ok(graph) => live.replace(graph),
                Err(error) => return error,
            }
        }
    }

    fn reconnect(&self, live: &LiveGraph) -> Client {
        loop {
            thread::sleep(RETRY_DELAY);
            // 오래 꺼져 있을 때 같은 오류를 1초마다 적지 않는다.
            if let Ok((client, graph)) = connect(&self.config) {
                live.replace(graph);
                return client;
            }
        }
    }
}

// ---------------------------------------------------------------------------
// 도우미: 이 파일 안에서만 쓴다.
// ---------------------------------------------------------------------------

/// `knowledge_graph/supply/postgres_store.py`가 같은 이름으로 알린다.
const LISTEN_QUERY: &str = "LISTEN graph_changed";
const RETRY_DELAY: Duration = Duration::from_secs(1);
const CONNECT_TIMEOUT: Duration = Duration::from_secs(5);
/// 신호를 기다리기만 하면 상대가 말없이 사라져도 모른다. 이만큼 조용하면
/// 살아 있는지 확인한다.
const KEEPALIVE_TIME: Duration = Duration::from_secs(10);

fn create_config(url: &str) -> Result<Config, String> {
    let mut config: Config = url.parse().map_err(describe)?;
    config
        .connect_timeout(CONNECT_TIMEOUT)
        .keepalives_idle(KEEPALIVE_TIME)
        .keepalives_interval(KEEPALIVE_TIME)
        .keepalives_retries(3);
    Ok(config)
}

fn connect(config: &Config) -> Result<(Client, Graph), String> {
    let mut client = config.connect(NoTls).map_err(describe)?;
    client.batch_execute(LISTEN_QUERY).map_err(describe)?;
    let graph = read_and_report(&mut client)?;
    Ok((client, graph))
}

fn read_and_report(client: &mut Client) -> Result<Graph, String> {
    let started = Instant::now();
    let graph = read_graph(client)?;
    eprintln!(
        "관계 {}줄, 종목 {}개를 메모리에 올림 ({}ms)",
        graph.count_relations(),
        graph.count_stocks(),
        started.elapsed().as_millis()
    );
    Ok(graph)
}

fn wait_for_change(client: &mut Client) -> Result<(), String> {
    let mut signals = client.notifications();
    let first = signals.blocking_iter().next().map_err(describe)?;
    if first.is_none() {
        return Err("postgres: connection closed".into());
    }
    // 밀린 신호는 한 번만 읽으면 된다.
    while signals.iter().next().map_err(describe)?.is_some() {}
    Ok(())
}

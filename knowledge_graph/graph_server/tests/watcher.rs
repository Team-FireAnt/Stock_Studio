//! 신호를 받아 그래프를 바꾸는지, 끊겨도 놓치지 않는지 진짜 PostgreSQL로 본다.
//!
//! `TEST_DATABASE_URL`이 없으면 건너뛴다. 신호는 데이터베이스 전체에 퍼진다.
//! 다른 시험의 신호로 우연히 통과하지 않게, 시험마다 데이터베이스를 새로 만든다.

use std::sync::Arc;
use std::thread;
use std::time::{Duration, Instant};

use graph_server::live_graph::LiveGraph;
use graph_server::watcher::Watcher;
use postgres::{Client, NoTls};

const SCHEMA: &str = include_str!("../../supply/schema.sql");
const AT: i64 = 1_768_402_800;

struct Database {
    name: &'static str,
    client: Client,
    admin: Client,
    watched_url: String,
}

impl Database {
    fn create(name: &'static str) -> Option<Self> {
        let Ok(url) = std::env::var("TEST_DATABASE_URL") else {
            eprintln!("skipped: TEST_DATABASE_URL is not set");
            return None;
        };
        let mut admin = Client::connect(&url, NoTls).unwrap();
        for query in ["DROP DATABASE IF EXISTS", "CREATE DATABASE"] {
            admin.batch_execute(&format!("{query} {name}")).unwrap();
        }
        let (server, _) = url.rsplit_once('/').unwrap();
        let mut client = Client::connect(&format!("{server}/{name}"), NoTls).unwrap();
        client.batch_execute(SCHEMA).unwrap();
        client
            .batch_execute(
                "INSERT INTO graph_info (data_start) VALUES ('2015-01-02');
                 INSERT INTO stocks VALUES ('000660', 'SK하이닉스');",
            )
            .unwrap();
        let watched_url = format!("{server}/{name}?application_name={name}");
        Some(Self {
            name,
            client,
            admin,
            watched_url,
        })
    }

    fn save_supplier(&mut self, seller: &str) {
        let query = "INSERT INTO relations (relation_id, relation_type, from_id, to_id,
                contract_id, status, known_at, valid_until, evidence, source_url)
            VALUES ($1, 'supply', $1, '000660', $1, 'active', '2026-01-01', '2026-12-31',
                '근거', 'https://example.com')";
        self.client.execute(query, &[&seller]).unwrap();
    }

    fn run(&mut self, query: &str) {
        self.client.batch_execute(query).unwrap();
    }

    fn wait_until(&mut self, condition: &str) {
        let query = format!(
            "SELECT count(*) FROM pg_stat_activity
             WHERE application_name = '{}' AND {condition}",
            self.name
        );
        // 트랜잭션 안에서는 처음 본 접속 목록이 그대로 나와서 매번 지운다.
        wait(|| {
            self.run("SELECT pg_stat_clear_snapshot()");
            self.client.query_one(&query, &[]).unwrap().get::<_, i64>(0) == 1
        });
    }

    fn cut_connection(&mut self) {
        let query = "SELECT pg_terminate_backend(pid) FROM pg_stat_activity
            WHERE application_name = $1";
        assert_eq!(self.client.query(query, &[&self.name]).unwrap().len(), 1);
    }
}

impl Drop for Database {
    fn drop(&mut self) {
        let query = format!("DROP DATABASE {} WITH (FORCE)", self.name);
        let _ = self.admin.batch_execute(&query);
    }
}

fn wait(mut is_done: impl FnMut() -> bool) {
    let started = Instant::now();
    while !is_done() {
        assert!(started.elapsed() < Duration::from_secs(8), "too late");
        thread::sleep(Duration::from_millis(5));
    }
}

fn watch(url: &str) -> Arc<LiveGraph> {
    let (watcher, graph) = Watcher::start(url).unwrap();
    let live = Arc::new(LiveGraph::new(graph));
    let watched = Arc::clone(&live);
    thread::spawn(move || watcher.run(&watched));
    live
}

fn count_suppliers(live: &LiveGraph) -> usize {
    live.get().find_suppliers("000660", AT).unwrap().len()
}

#[test]
fn signal_changes_the_graph_within_a_second() {
    let Some(mut database) = Database::create("watch_signal") else {
        return;
    };
    let live = watch(&database.watched_url);
    assert_eq!(count_suppliers(&live), 0);
    database.save_supplier("042700");
    let started = Instant::now();
    database.run("NOTIFY graph_changed");
    wait(|| count_suppliers(&live) == 1);
    assert!(started.elapsed() < Duration::from_secs(1));
}

#[test]
fn v28_changed_gaps_are_read_without_restarting() {
    let Some(mut database) = Database::create("watch_gaps") else {
        return;
    };
    let live = watch(&database.watched_url);
    assert!(live.get().is_trading("000660", AT));
    database.run(
        "INSERT INTO trading_gaps VALUES ('000660', '2026-01-01', NULL, '거래정지');
         NOTIFY graph_changed",
    );
    wait(|| !live.get().is_trading("000660", AT));
}

#[test]
fn change_while_disconnected_is_read_after_reconnecting() {
    let Some(mut database) = Database::create("watch_cut") else {
        return;
    };
    database.save_supplier("042700");
    let live = watch(&database.watched_url);
    database.cut_connection();
    // 다시 연결하기 전이라 이 신호는 받지 못한다.
    database.save_supplier("900002");
    database.run("NOTIFY graph_changed");
    assert_eq!(count_suppliers(&live), 1);
    wait(|| count_suppliers(&live) == 2);
    // 다시 연결한 뒤에도 신호를 받는다.
    database.save_supplier("900003");
    database.run("NOTIFY graph_changed");
    wait(|| count_suppliers(&live) == 3);
}

#[test]
fn change_while_reading_is_not_missed() {
    let Some(mut database) = Database::create("watch_order") else {
        return;
    };
    // 읽기를 도중에 세워 두고, 그사이에 관계를 바꾸고 알린다.
    database.run("BEGIN; LOCK TABLE stocks IN ACCESS EXCLUSIVE MODE");
    let url = database.watched_url.clone();
    let starting = thread::spawn(move || watch(&url));
    database.wait_until("wait_event_type = 'Lock'");
    database.save_supplier("042700");
    database.run("NOTIFY graph_changed; COMMIT");
    let live = starting.join().unwrap();
    wait(|| count_suppliers(&live) == 1);
}

#[test]
fn old_graph_stays_when_saved_graph_is_unreadable() {
    let Some(mut database) = Database::create("watch_broken") else {
        return;
    };
    database.save_supplier("042700");
    let live = watch(&database.watched_url);
    database.run("ALTER TABLE relations RENAME TO hidden; NOTIFY graph_changed");
    thread::sleep(Duration::from_millis(1500));
    assert_eq!(count_suppliers(&live), 1);
    database.run("ALTER TABLE hidden RENAME TO relations");
    database.save_supplier("900002");
    wait(|| count_suppliers(&live) == 2);
}

#[test]
fn server_does_not_start_without_a_saved_graph() {
    let Some(mut database) = Database::create("watch_empty") else {
        return;
    };
    database.run("DELETE FROM graph_info");
    let error = Watcher::start(&database.watched_url).err().unwrap();
    assert!(error.contains("graph_info is empty"), "{error}");
}

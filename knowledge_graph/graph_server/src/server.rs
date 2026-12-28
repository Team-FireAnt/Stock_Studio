//! 연결을 받아 질문마다 답한다. 연결 하나를 스레드 하나가 맡는다.

use std::io::{self, BufReader, BufWriter, Write};
use std::net::{TcpListener, TcpStream};
use std::sync::Arc;
use std::thread;

use crate::commands::answer;
use crate::live_graph::LiveGraph;
use crate::resp::{read_command, write_reply, ReadError, Reply};

/// 끝나지 않는다. 연결 하나가 잘못돼도 다른 연결은 그대로 답한다.
pub fn serve(listener: TcpListener, graph: Arc<LiveGraph>) {
    for stream in listener.incoming() {
        let graph = Arc::clone(&graph);
        let started = stream.and_then(|stream| {
            thread::Builder::new().spawn(move || {
                // 상대가 갑자기 끊은 것은 흔한 일이라 이 연결만 끝낸다.
                let _ = answer_connection(&stream, &graph);
            })
        });
        if let Err(error) = started {
            eprintln!("error: connection: {error}");
        }
    }
}

fn answer_connection(stream: &TcpStream, graph: &LiveGraph) -> io::Result<()> {
    // 짧은 답을 모았다가 늦게 보내지 않게 한다.
    stream.set_nodelay(true)?;
    let mut reader = BufReader::new(stream);
    let mut writer = BufWriter::new(stream);
    loop {
        match read_command(&mut reader) {
            Ok(Some(words)) => write_reply(&mut writer, &answer(&graph.get(), &words))?,
            Ok(None) => return Ok(()),
            Err(ReadError::Io(error)) => return Err(error),
            Err(ReadError::Protocol(message)) => {
                write_reply(&mut writer, &Reply::Error(message))?;
                return writer.flush();
            }
        }
        // 질문이 한꺼번에 여러 개 왔으면 답도 모아서 보낸다.
        if reader.buffer().is_empty() {
            writer.flush()?;
        }
    }
}

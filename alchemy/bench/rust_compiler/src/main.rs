use alchemy_compiler_bench::compile_source;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Instant;

/// compile <파일>              한 번 컴파일해서 출력
/// batch <파일>                \0으로 나눈 여러 소스를 컴파일해서 출력 (결과 비교용)
/// load <파일> <요청 수> <일꾼 수>  한꺼번에 들어온 요청을 처리하고 요청별 완료 시각(ns)을 출력
fn main() {
    let args: Vec<String> = std::env::args().collect();
    let source = std::fs::read_to_string(&args[2]).expect("파일을 읽을 수 없습니다.");
    match args[1].as_str() {
        "compile" => print!("{}", compile_source(&source).unwrap_or_else(|e| e)),
        "batch" => {
            let done: Vec<String> = source.split('\0').map(|s| compile_source(s).unwrap_or_else(|e| e)).collect();
            print!("{}", done.join("\0"));
        }
        "load" => {
            let (count, workers): (usize, usize) = (args[3].parse().unwrap(), args[4].parse().unwrap());
            for _ in 0..200 {
                std::hint::black_box(compile_source(&source).unwrap());
            }
            let (next, start) = (AtomicUsize::new(0), Instant::now());
            let mut done: Vec<u128> = std::thread::scope(|scope| {
                let jobs: Vec<_> = (0..workers)
                    .map(|_| {
                        scope.spawn(|| {
                            let mut times = Vec::with_capacity(count);
                            while next.fetch_add(1, Ordering::Relaxed) < count {
                                std::hint::black_box(compile_source(&source).unwrap());
                                times.push(start.elapsed().as_nanos());
                            }
                            times
                        })
                    })
                    .collect();
                jobs.into_iter().flat_map(|job| job.join().unwrap()).collect()
            });
            done.sort_unstable();
            println!("{}", done.iter().map(u128::to_string).collect::<Vec<_>>().join(" "));
        }
        other => panic!("알 수 없는 명령: {other}"),
    }
}

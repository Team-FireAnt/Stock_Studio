//! 화면에 주는 JSON이 정답 파일과 같은지 확인한다. 모양은 이슈 #72에 있다.

use std::fs;
use std::process::Command;

const EXAMPLES: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/../examples/expected");

fn run_json(strategy: &str) -> String {
    let output = Command::new(env!("CARGO_BIN_EXE_alchemy-vm"))
        .arg(format!("{EXAMPLES}/{strategy}.alc"))
        .arg(format!("{EXAMPLES}/bars.tsv"))
        .arg("--json")
        .output()
        .unwrap();
    String::from_utf8(output.stdout).unwrap()
}

fn read_expected(strategy: &str) -> String {
    fs::read_to_string(format!("{EXAMPLES}/{strategy}.expected.json")).unwrap()
}

#[test]
fn successful_run_matches_expected_json() {
    assert_eq!(run_json("trade"), read_expected("trade"));
}

#[test]
fn compile_error_matches_expected_json() {
    assert_eq!(run_json("no_stop"), read_expected("no_stop"));
}

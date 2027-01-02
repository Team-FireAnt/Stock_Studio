//! 기준 종목명은 호출자가 공급한 시점의 종목 목록에서만 찾는다(R25).
use std::collections::BTreeMap;

use alchemy_module::{is_stock_code, json::Json};

use crate::lexer::is_invisible;

/// 이름별로 하나의 코드만 보관한다. 동명 종목은 None으로 남겨 순서에 따른 선택을 막는다.
#[derive(Debug, Default)]
pub struct StockCatalog {
    codes: BTreeMap<String, Option<String>>,
}

impl StockCatalog {
    /// 시세 서비스의 {"stocks":[{"name":"…","code":"…"}]} 응답을 읽는다.
    pub fn from_json(text: &str) -> Result<Self, String> {
        let root = Json::parse(text.strip_prefix('\u{feff}').unwrap_or(text))?;
        let rows = root
            .get("stocks")
            .and_then(Json::as_array)
            .ok_or("종목 목록에 stocks 배열이 필요합니다.")?;
        let mut catalog = Self::default();
        for (i, row) in rows.iter().enumerate() {
            let field = |key| {
                row.get(key)
                    .and_then(Json::as_str)
                    .ok_or_else(|| format!("stocks[{i}]의 {key}에 문자열이 필요합니다."))
            };
            let name = key(field("name")?).map_err(|why| format!("stocks[{i}]: {why}"))?;
            let code = field("code")?;
            if !is_stock_code(code) {
                return Err(format!(
                    "stocks[{i}]의 code에 여섯 글자 종목 코드를 적으세요."
                ));
            }
            catalog
                .codes
                .entry(name)
                .and_modify(|known| {
                    if known.as_deref() != Some(code) {
                        *known = None;
                    }
                })
                .or_insert_with(|| Some(code.to_owned()));
        }
        Ok(catalog)
    }

    /// 검사한 소스에서 기준 종목 선언만 코드로 고정한다. 주석과 원래 줄바꿈은 유지한다.
    pub fn resolve_source(&self, source: &str) -> Result<String, crate::Diagnostic> {
        let Some(leader) = crate::analyze(source, self)?.draft.leader else {
            return Ok(source.to_owned());
        };
        // 위치는 BOM을 뺀 원문의 글자 기준이다. CRLF는 줄 하나로 센다.
        let span = leader.span;
        let mut line = source.strip_prefix('\u{feff}').unwrap_or(source);
        for _ in 1..span.start.line {
            let at = line.find(['\r', '\n']).expect("검사한 leader 선언의 줄");
            let ending = &line[at..];
            line = ending.strip_prefix("\r\n").unwrap_or(&ending[1..]);
        }
        let byte = |column: usize| {
            let n: usize = line.chars().take(column - 1).map(char::len_utf8).sum();
            source.len() - line.len() + n
        };
        let mut saved = source.to_owned();
        saved.replace_range(
            byte(span.start.column + 1)..byte(span.end.column - 1),
            &leader.code,
        );
        Ok(saved)
    }

    pub(crate) fn resolve(&self, name: &str) -> Result<String, String> {
        let name = key(name)?;
        // 정상 코드는 파서에서 이미 확정했다. 숫자로만 쓴 값과 6자리 코드 오타를 이름으로 재해석하지 않는다.
        let bytes = name.as_bytes();
        if bytes.iter().all(u8::is_ascii_digit)
            || (bytes.len() == 6
                && bytes[0].is_ascii_digit()
                && bytes.iter().all(u8::is_ascii_alphanumeric))
        {
            return Err(
                "종목 코드는 첫 글자가 숫자인 여섯 글자입니다. 숫자와 영문 대문자로 적으세요."
                    .into(),
            );
        }
        match self.codes.get(&name) {
            Some(Some(code)) => Ok(code.clone()),
            Some(None) => Err("같은 이름의 종목이 여러 개입니다. 시장을 확인하고 여섯 글자 종목 코드를 적으세요.".into()),
            None if self.codes.is_empty() => Err("종목명을 확인할 목록이 없습니다. 종목 목록을 제공하거나 여섯 글자 종목 코드를 적으세요.".into()),
            None => Err("종목 목록에 정확히 일치하는 이름이 없습니다. 전체 종목명이나 여섯 글자 종목 코드를 적으세요.".into()),
        }
    }
}

fn key(name: &str) -> Result<String, &'static str> {
    if name
        .chars()
        .any(|c| c.is_control() || is_invisible(c) || matches!(c, '\u{2028}' | '\u{2029}'))
    {
        return Err("종목명에서 제어 문자나 보이지 않는 문자를 지우세요.");
    }
    let name = name.trim();
    if name.is_empty() {
        return Err("기준 종목의 전체 이름이나 여섯 글자 종목 코드를 적으세요.");
    }
    Ok(name.to_ascii_lowercase())
}

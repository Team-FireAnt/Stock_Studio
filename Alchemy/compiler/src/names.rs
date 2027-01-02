//! 언어가 정해 둔 이름의 목록이다. 함수, 출력문, 색, 표식 모양과 다시 정의할 수 없는 이름을 여기서만 고친다.

use alchemy_module::{Field, WindowOp};

use crate::lexer::find_keyword;

pub fn find_window(name: &str) -> Option<WindowOp> {
    Some(match name {
        "sma" => WindowOp::Sma,
        "highest" => WindowOp::Highest,
        "lowest" => WindowOp::Lowest,
        "ema" => WindowOp::Ema,
        "rsi" => WindowOp::Rsi,
        "stdev" => WindowOp::Stdev,
        _ => return None,
    })
}

/// 값을 돌려주는 함수.
pub fn is_function(name: &str) -> bool {
    find_window(name).is_some()
        || matches!(
            name,
            "crosses_above" | "crosses_below" | "within" | "contains_stock" | "stock_count"
        )
}

/// 문장으로만 쓰는 출력과 주문.
pub fn is_statement(name: &str) -> bool {
    matches!(name, "plot" | "marker" | "hline" | "panel" | "buy" | "sell")
}

pub fn is_reserved(name: &str) -> bool {
    find_keyword(name).is_some()
        || crate::source_fields::find(name).is_some()
        || is_function(name)
        || is_statement(name)
        || matches!(
            name,
            "leader"
                | "market"
                | "fill"
                | "bar_close"
                | "candle"
                | "stop_loss"
                | "half"
                | "all"
                | "vs"
                | "my"
                | "last"
                | "day"
                | "bar"
        )
}

pub fn find_color(name: &str) -> Option<String> {
    let color = match name {
        "빨강" | "red" => "#E53935",
        "주황" | "orange" => "#FB8C00",
        "노랑" | "yellow" => "#FDD835",
        "초록" | "green" => "#43A047",
        "파랑" | "blue" => "#1E88E5",
        "보라" | "purple" => "#8E24AA",
        "회색" | "gray" => "#757575",
        "검정" | "black" => "#212121",
        _ => {
            let digits = name.strip_prefix('#')?;
            let is_hex = digits.len() == 6 && digits.bytes().all(|byte| byte.is_ascii_hexdigit());
            return is_hex.then(|| name.to_ascii_uppercase());
        }
    };
    Some(color.into())
}

pub fn find_shape(name: &str) -> Option<&'static str> {
    Some(match name {
        "원" | "circle" => "circle",
        "별" | "star" => "star",
        "위" | "up" => "up",
        "아래" | "down" => "down",
        _ => return None,
    })
}

/// 모르는 이름에 무엇을 쓰면 되는지 알려 준다.
pub fn suggest_name(name: &str) -> String {
    if name.starts_with("leader.contract") {
        return "공급계약 사건은 아직 지원하지 않습니다.".into();
    }
    let Some((group, _)) = name.split_once('.') else {
        return format!("쓰기 전에 {name} = … 줄로 먼저 정의하세요.");
    };
    let prefix = format!("{group}.");
    let names = Field::ALL
        .iter()
        .filter_map(|field| crate::source_fields::source_name(*field))
        .filter(|name| name.starts_with(&prefix))
        .collect::<Vec<_>>();
    if names.is_empty() {
        return "점으로 이은 이름은 my.shares처럼 정해진 것만 쓸 수 있습니다.".into();
    }
    format!("쓸 수 있는 이름: {}", names.join(", "))
}

const NO_BUY_MAX: &str =
    "살 수 있는 만큼 사는 주문은 아직 지원하지 않습니다. buy(10주)처럼 주 수를 적으세요.";

pub fn suggest_order(name: &str) -> &'static str {
    match name {
        "buy_max" => NO_BUY_MAX,
        _ => "if 안에는 buy(10주)나 sell(10주)를 적으세요.",
    }
}

pub fn suggest_function(name: &str) -> &'static str {
    match name {
        "buy_max" => NO_BUY_MAX,
        "bollinger" | "bb" => {
            "볼린저밴드는 sma(close, 20) + 2 * stdev(close, 20)처럼 직접 적으세요."
        }
        "macd" => "MACD는 ema(close, 12) - ema(close, 26)처럼 직접 적으세요.",
        "vwap" => "VWAP은 day.value / day.volume으로 적으세요.",
        "std" | "stddev" => "표준편차는 stdev(close, 20)으로 적으세요.",
        "max" | "min" => "최고가와 최저가는 highest(high, 20), lowest(low, 20)으로 적으세요.",
        _ => {
            "쓸 수 있는 함수: sma, ema, rsi, stdev, highest, lowest, crosses_above, crosses_below, within, contains_stock, stock_count"
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fixed_names_cannot_be_redefined() {
        for name in [
            "on",
            "guard",
            "close",
            "stock",
            "sma",
            "stdev",
            "within",
            "plot",
            "buy",
            "leader",
            "market",
            "my",
            "fill",
            "bar_close",
            "candle",
            "stop_loss",
        ] {
            assert!(is_reserved(name), "{name}");
        }
        // 종류 이름은 첫 줄에서만 뜻이 있어 변수로 쓸 수 있다.
        for name in ["chart", "trade", "평균", "Close", "leader_close"] {
            assert!(!is_reserved(name), "{name}");
        }
    }

    #[test]
    fn colors_become_hex() {
        assert_eq!(find_color("빨강").as_deref(), Some("#E53935"));
        assert_eq!(find_color("#aabbcc").as_deref(), Some("#AABBCC"));
        for name in ["", "분홍", "#12345", "#1234567", "#12345g", "aabbcc"] {
            assert_eq!(find_color(name), None, "{name}");
        }
    }
}

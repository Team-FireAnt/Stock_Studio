//! 명령줄의 인자를 읽는다(명세 10.2, 접점 5장).

use std::ffi::OsString;
use std::path::PathBuf;

use alchemy_module::fixed::{parse_decimal, SCALE};
use alchemy_vm::account::Costs;
use alchemy_vm::plan::Plan;
use alchemy_vm::runner::{Execution, Settings, StopMode, TraceRequest};

const MEGABYTE: usize = 1 << 20;

pub const USAGE: &str = "사용법:
  alchemy-vm STRATEGY BARS [--json [--hits] [--after MINUTES] [--progress] [--no-drawings] [--no-signals]] [--halts FILE] [공통]
  alchemy-vm STRATEGY --stream [--external-fills] [--no-drawings] [--no-signals] [공통]
STRATEGY는 .alc면 소스이고, 다른 이름이면 저장한 모듈이다. BARS는 끝난 봉의 TSV 파일이다.
공통:
  --cash WON [--fee PCT] [--tax PCT]   처음 현금으로 여러 종목을 함께 사고판다
  --trade-from T                       이 시각(Unix 초)부터 끝난 봉에서만 주문한다
  --trace CODE FROM TO                 이 종목의 조건 값을 봉마다 적는다
  --graph HOST:PORT                    기준 종목의 관계를 서버에 묻는다
  --stop-mode MODE                     bar_close(기본), trade_tick, bar_low_estimate
  --memory-limit MB                    지표와 결과가 이만큼을 넘게 쓰면 까닭을 알리고 멈춘다
파일 모드:
  --json          결과를 JSON 하나로 적는다. 없으면 탭으로 나눈 줄로 적는다
  --hits          조건마다 맞은 봉의 수를 더한다
  --after MINUTES  신호가 맞은 뒤 이만큼 지났을 때의 수익률을 더한다. 여러 종목을 섞어 넣을 수 있다
  --progress      표준 오류에 progress 0.42처럼 적는다
  --halts FILE    거래정지 기록으로 체결되지 못한 까닭을 가린다
장중:
  --stream           표준입력에서 봉을 한 줄 받을 때마다 결과 한 줄을 적는다
  --external-fills   체결을 흉내 내지 않고 주문 의도만 낸다. 체결은 표준입력으로 알려 준다";

pub struct Arguments {
    pub strategy: PathBuf,
    pub mode: Mode,
    pub graph: Option<String>,
    /// 거짓이면 결과에서 선, 표식, 기준선을 뺀다.
    pub draws: bool,
    /// 거짓이면 결과에서 `signal`이 맞은 봉을 뺀다.
    signals: bool,
    /// 지표와 결과가 쓸 수 있는 메모리(바이트).
    memory_limit: Option<usize>,
    cash: Option<i64>,
    costs: Costs,
    trade_from: Option<i64>,
    trace: Option<TraceRequest>,
    stop_mode: Option<StopMode>,
}

pub enum Mode {
    File {
        bars: PathBuf,
        halts: Option<PathBuf>,
        /// 없으면 탭으로 나눈 줄로 적는다.
        json: Option<JsonOptions>,
    },
    Stream {
        is_external: bool,
    },
}

#[derive(Clone, Copy, Default)]
pub struct JsonOptions {
    pub hits: bool,
    /// 신호가 맞고 몇 분 뒤의 수익률을 셈할지.
    pub after_minutes: Option<i64>,
    pub progress: bool,
}

impl Arguments {
    pub fn parse(inputs: impl IntoIterator<Item = OsString>) -> Result<Self, String> {
        let mut inputs = inputs.into_iter();
        let (Some(strategy), Some(bars)) = (inputs.next(), inputs.next()) else {
            return Err(USAGE.into());
        };
        let is_stream = bars == "--stream";
        let (mut is_json, mut is_external) = (false, false);
        let (mut draws, mut signals, mut memory_limit) = (true, true, None);
        let mut json = JsonOptions::default();
        let (mut halts, mut graph, mut cash, mut stop_mode) = (None, None, None, None);
        let (mut fee_pct, mut tax_pct) = (None, None);
        let (mut trade_from, mut trace) = (None, None);
        while let Some(option) = inputs.next() {
            let name = option.to_str().unwrap_or_default().to_string();
            let mut value = |what: &str| {
                inputs
                    .next()
                    .and_then(|text| text.into_string().ok())
                    .ok_or_else(|| format!("{name} 뒤에 {what}이 필요합니다.\n{USAGE}"))
            };
            match name.as_str() {
                "--json" if !is_stream => is_json = true,
                "--hits" if !is_stream => json.hits = true,
                "--after" if !is_stream => {
                    json.after_minutes = Some(parse_minutes(&value("분")?)?);
                }
                "--progress" if !is_stream => json.progress = true,
                // 정지 기록은 켤 때 한 번만 읽어서 장중에 생긴 정지를 알 수 없다.
                "--halts" if !is_stream => halts = Some(PathBuf::from(value("파일 이름")?)),
                "--external-fills" if is_stream => is_external = true,
                "--no-drawings" => draws = false,
                "--no-signals" => signals = false,
                "--memory-limit" => memory_limit = Some(parse_megabytes(&value("크기")?)?),
                "--graph" => graph = Some(value("서버 주소")?),
                "--cash" => cash = Some(parse_cash(&value("금액")?)?),
                "--fee" => fee_pct = Some(parse_percent(&value("퍼센트")?)?),
                "--tax" => tax_pct = Some(parse_percent(&value("퍼센트")?)?),
                "--trade-from" => trade_from = Some(parse_time(&value("시각")?)?),
                "--stop-mode" => {
                    let name = value("손절 방법")?;
                    stop_mode = Some(StopMode::find(&name).ok_or_else(|| {
                        format!("--stop-mode는 bar_close, trade_tick, bar_low_estimate 가운데 하나입니다: {name}")
                    })?);
                }
                "--trace" => {
                    let stock = value("종목 코드")?;
                    let from = parse_time(&value("시작 시각")?)?;
                    let to = parse_time(&value("끝 시각")?)?;
                    if from > to {
                        return Err(format!("--trace의 시작이 끝보다 늦습니다: {from}, {to}"));
                    }
                    trace = Some(TraceRequest { stock, from, to });
                }
                _ => return Err(format!("쓸 수 없는 옵션입니다: {name}\n{USAGE}")),
            }
        }
        if !(draws && signals) && !is_stream && !is_json {
            return Err(
                "--no-drawings와 --no-signals는 --json이나 --stream과 함께 써야 합니다.".into(),
            );
        }
        if (json.hits || json.progress || json.after_minutes.is_some()) && !is_json {
            return Err("--hits, --after, --progress는 --json과 함께 써야 합니다.".into());
        }
        if cash.is_none() && (fee_pct.is_some() || tax_pct.is_some()) {
            return Err("--fee와 --tax는 --cash와 함께 써야 합니다.".into());
        }
        if is_external && cash.is_some() {
            return Err("--external-fills에서는 계좌가 현금과 비용을 셈합니다. --cash, --fee, --tax를 빼세요.".into());
        }
        if is_external && stop_mode == Some(StopMode::BarLowEstimate) {
            return Err("bar_low_estimate는 지난 봉으로 어림할 때만 씁니다. --external-fills와 함께 쓸 수 없습니다.".into());
        }
        if !is_stream && stop_mode == Some(StopMode::TradeTick) {
            return Err("봉 파일에는 체결이 없어 trade_tick으로 손절할 수 없습니다. --stream으로 봉과 체결을 함께 넣거나 bar_close를 쓰세요.".into());
        }
        Ok(Self {
            strategy: strategy.into(),
            mode: match is_stream {
                true => Mode::Stream { is_external },
                false => Mode::File {
                    bars: bars.into(),
                    halts,
                    json: is_json.then_some(json),
                },
            },
            graph,
            draws,
            signals,
            memory_limit,
            cash,
            costs: Costs {
                fee_pct: fee_pct.unwrap_or(0),
                tax_pct: tax_pct.unwrap_or(0),
            },
            trade_from,
            trace,
            stop_mode,
        })
    }

    pub fn is_external(&self) -> bool {
        matches!(self.mode, Mode::Stream { is_external: true })
    }

    pub fn after_minutes(&self) -> Option<i64> {
        match self.mode {
            Mode::File { json, .. } => json.and_then(|json| json.after_minutes),
            Mode::Stream { .. } => None,
        }
    }

    /// 실행 하나가 서버의 메모리를 다 쓰지 못하게 한다(명세 11.1).
    pub fn check_memory(&self, used: usize) -> Result<(), String> {
        match self.memory_limit {
            Some(limit) if used > limit => Err(format!(
                "메모리를 {}MB 넘게 써서 멈췄습니다. 종목 수, 기간, 지표의 길이 가운데 하나를 줄이세요.",
                limit / MEGABYTE
            )),
            _ => Ok(()),
        }
    }

    /// 여러 종목의 봉을 섞어 받는지.
    pub fn allows_many_stocks(&self) -> bool {
        self.cash.is_some() || self.is_external() || self.after_minutes().is_some()
    }

    pub fn settings(&self, plan: &Plan) -> Settings {
        let mut settings = Settings::new(plan);
        settings.cash = self.cash;
        settings.costs = self.costs;
        settings.trade_from = self.trade_from;
        settings.trace = self.trace.clone();
        settings.draws = self.draws;
        settings.signals = self.signals;
        settings.counts_hits = match self.mode {
            Mode::File { json, .. } => json.is_some_and(|json| json.hits),
            Mode::Stream { .. } => false,
        };
        if self.is_external() {
            settings.execution = Execution::External;
            settings.stop_mode = StopMode::TradeTick;
        }
        if let Some(stop_mode) = self.stop_mode {
            settings.stop_mode = stop_mode;
        }
        settings
    }
}

fn parse_cash(text: &str) -> Result<i64, String> {
    parse_decimal(text.as_bytes())
        .ok()
        .filter(|cash| *cash > 0)
        .ok_or_else(|| format!("--cash에는 0보다 큰 금액이 필요합니다: {text}"))
}

fn parse_percent(text: &str) -> Result<i64, String> {
    parse_decimal(text.as_bytes())
        .ok()
        .filter(|percent| *percent < 100 * SCALE)
        .ok_or_else(|| format!("수수료와 세금은 0 이상 100 미만의 %여야 합니다: {text}"))
}

fn parse_megabytes(text: &str) -> Result<usize, String> {
    let limit = text.parse::<usize>().ok().filter(|limit| *limit > 0);
    limit
        .and_then(|limit| limit.checked_mul(MEGABYTE))
        .ok_or_else(|| format!("--memory-limit에는 0보다 큰 MB가 필요합니다: {text}"))
}

fn parse_minutes(text: &str) -> Result<i64, String> {
    text.parse()
        .map_err(|_| format!("--after에는 몇 분인지 정수로 적어야 합니다: {text}"))
}

fn parse_time(text: &str) -> Result<i64, String> {
    text.parse()
        .map_err(|_| format!("시각은 Unix 초로 적어야 합니다: {text}"))
}

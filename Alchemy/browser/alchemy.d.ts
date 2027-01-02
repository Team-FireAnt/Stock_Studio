// 브라우저 VM이 받고 주는 모양이다(docs/interfaces.md 5장, 화면 명세 8.2, Alchemy 명세 10장).
// 바꾸려면 화면을 만드는 사람과 먼저 정하고 vm/src/browser.rs를 함께 고친다.

/** wasm 파일의 바이트나 미리 컴파일한 모듈로 VM을 띄운다. 오래 걸리는 계산이 화면을 멈추지 않게 Worker에서 부른다. */
export function loadAlchemy(wasm: ArrayBuffer | Uint8Array | WebAssembly.Module): Promise<Alchemy>;

/**
 * 코드나 봉이 틀리면 던지지 않고 `ok: false`와 까닭을 준다.
 * 메모리가 모자라 VM이 멈췄거나 이어받던 계산이 사라졌을 때만 던진다. VM은 스스로 다시 띄우므로 이어서 불러도 된다.
 */
export interface Alchemy {
  /**
   * 봉 없이 코드를 검사한다. 매수가 있으면 on 앞에 stop_loss = 3%처럼 한 줄로 선언한다.
   * 천·만·천만·억 뒤에는 3만원, 3만주처럼 원이나 주를 붙인다. 빠지면 E_LITERAL을 반환한다.
   */
  check(source: string): CheckResult;
  /** 끝난 봉으로 계좌까지 계산한다. 서버의 백테스트와 같은 규칙이다. */
  run(request: RunRequest): Report;
  /** 차트에 그릴 값과 마지막 봉의 조건을 구한다. */
  evaluate(request: EvaluateRequest): Evaluated;
  /** `evaluate`와 같고, 이어서 넣을 수 있게 계산을 남겨 둔다. 다 쓰면 `close`한다. 실패하면 `session`은 0이다. */
  open(request: EvaluateRequest): { session: number; result: Evaluated };
  /** 끝난 봉을 더 넣는다. 더 넣은 봉의 값만 준다. */
  push(session: number, bars: Bars[]): Evaluated;
  /** 만들어지는 봉 하나의 값을 구한다. 상태는 그대로라서 틱마다 불러도 된다. */
  peek(session: number, bars: Bars[]): Evaluated;
  close(session: number): void;
}

export type Side = "buy" | "sell";
export type StrategyKind = "chart" | "trade";
/** 단위가 없으면 빈 글자다. */
export type Unit = "원" | "주" | "%" | "";

// ---------------------------------------------------------------- 검사

/** 소스의 한 자리. 줄과 칸은 1부터 유니코드 글자 수로 세고, 끝은 마지막 글자의 다음 칸이다. */
export interface Range {
  line: number;
  column: number;
  end_line: number;
  end_column: number;
}

/** 실행하다 난 오류(`E_RUN`)는 소스의 자리를 알 수 없어 모두 `null`이다. */
export type AlchemyError = { type: string; message: string } & (Range | { [Key in keyof Range]: null });

/** 조건 카드에서 고칠 수 있는 숫자. `text`는 단위를 뺀 숫자이고, 자리도 숫자만 가리킨다. */
export interface CardValue extends Range {
  text: string;
  /** 소스에 적힌 그대로다. `원` `만원` `주` `%` `m`처럼 적는다. */
  unit: string;
}

export interface Card {
  kind: "buy" | "sell" | "stop_loss";
  /** 변수를 풀어 쓴 조건 하나. */
  text: string;
  /** `text`에 나오는 순서다. */
  values: CardValue[];
}

export interface CheckResult {
  ok: boolean;
  interval: string | null;
  /** 틀린 코드는 `null`이다. */
  kind: StrategyKind | null;
  required_fields: string[];
  requirements: { leader: boolean; relations: boolean; ticks: boolean; fills: boolean };
  /** 코드에 적힌 기준 종목. 자리는 따옴표를 포함한다. */
  leader: ({ code: string } & Range) | null;
  /** 값이 맞게 나오기 시작할 때까지 앞에 더 넣어야 하는 봉의 수. */
  warmup_bars: number;
  /** 준비할 봉이 너무 많아 줄였다. */
  warmup_capped: boolean;
  /** 그날의 첫 봉부터 넣어야 한다. */
  warmup_from_day_start: boolean;
  cards: Card[];
  unsupported_modes: {
    mode: "browser" | "backtest" | "live";
    reason: "interval_unavailable" | "field_unavailable";
  }[];
  errors: AlchemyError[];
}

// ---------------------------------------------------------------- 차트

/** 서버가 주는 봉 그대로다. `columns`에는 `t` `open` `high` `low` `close` `volume` `value` `prev_close`가 있고 순서는 상관없다. */
export interface Bars {
  code: string;
  /** `1m` … `240m` `1d` `1w` `1mo` `1y` `tick`. 코드의 `candle(…)`과 달라도 된다. */
  interval: string;
  columns: string[];
  rows: (number | string | null)[][];
}

export interface EvaluateRequest {
  source: string;
  code: string;
  /** `[계산할 종목, 기준 종목]`. 기준 종목은 코드가 그 가격을 읽을 때만 필요하다. */
  bars: Bars[];
  /** `known_at`(Unix 초)부터 알려진 관계. 넣지 않으면 모름이다. */
  relations?: Relation[] | null;
  /** 이 보유로 마지막 봉의 조건을 계산한다. 체결은 흉내 내지 않는다. */
  position?: Holding | null;
  /** 차트 전략이 `fill.*`로 읽는 매매 기록. 빈 배열은 매매가 없던 것이고, 넣지 않으면 모름이다. */
  orders?: TradeRecord[] | null;
}

export interface Relation {
  known_at: number;
  suppliers: string[] | null;
  customers: string[] | null;
}

export interface Holding {
  shares: number;
  avg_entry_price: number | null;
}

/** 서버의 매매 기록에서 읽는 칸. 다른 칸이 더 있어도 된다. 체결되지 않은 주문은 `filled_t`가 `null`이다. */
export interface TradeRecord {
  code: string;
  side: Side;
  shares: number;
  filled_t: number | null;
  price: number | null;
}

export interface Evaluated {
  ok: boolean;
  plots: Plot[];
  markers: { t: number; label: string; color: string; shape: Shape; price: number | null }[];
  hlines: { value: number | null; color: string; panel: string; unit: Unit }[];
  /**
   * 매매 전략을 현금 제한 없이 돌려 보고 낸 주문. `filled_t`가 있는 것이 체결된 것이다.
   * 아직 기다리는 주문은 체결되거나 끝난 봉에서 나온다. `position`을 넣었으면 비어 있다.
   */
  orders: PreviewOrder[];
  /** 마지막 봉의 조건. 넣은 봉이 없으면 비어 있다. */
  conditions: Condition[];
  /** 마지막 봉에서의 보유. 계산하지 못했으면 `null`이다. */
  position: Position | null;
  errors: AlchemyError[];
}

/** 백테스트 결과의 `orders`와 같은 모양이다. 시각은 Unix 초다. */
export interface PreviewOrder {
  code: string;
  side: Side;
  shares: number;
  reason: "strategy" | "stop_loss";
  order_type: "market" | "limit";
  limit_price: number | null;
  expires_t: number | null;
  ordered_t: number;
  signal_price: number | null;
  /** 체결된 봉이 끝난 시각. 체결되지 않았으면 `null`이다. */
  filled_t: number | null;
  price: number | null;
  fee: number;
  tax: number;
  /** 체결되지 않은 까닭. 체결됐으면 `null`이다. */
  unfilled: string | null;
  /** 호가에 맞지 않는 지정가일 때, 바로 아래와 위의 맞는 가격. */
  near_prices?: [below: number | null, above: number | null];
  /** 미리 보기에는 거래 목록이 없어 언제나 `null`이다. */
  trade_no: null;
  /** 주문을 낸 봉에서 본 조건의 값. */
  conditions: Condition[];
}

export type Shape = "circle" | "star" | "up" | "down";

export interface Plot {
  name: string;
  /** `#RRGGBB`. 코드에 적지 않았으면 빈 글자다. */
  color: string;
  /** 빈 글자면 가격 칸이다. */
  panel: string;
  unit: Unit;
  /** 넣은 봉과 같은 순서, 같은 수다. 모르는 자리는 `NaN`이다. 선마다 자기 버퍼라서 화면으로 넘길 수 있다. */
  values: Float64Array;
}

/** `left`와 `right`는 비교가 아닌 조건이면 `null`이다. 모르는 값도 `null`이다. */
export interface Condition {
  text: string;
  left: number | null;
  right: number | null;
  unit: Unit;
  passed: boolean | null;
}

export interface Position {
  shares: number;
  avg_entry_price: number | null;
  return_pct: number | null;
}

// ---------------------------------------------------------------- 백테스트

export interface RunRequest {
  source: string;
  /** 사고팔 종목. 같은 시각이면 앞에 적은 종목이 현금을 먼저 쓴다. */
  codes: string[];
  cash: number;
  fee_pct?: number;
  tax_pct?: number;
  /** 이 종목의 조건 값을 봉마다 적는다. 시각은 RFC 3339다. */
  trace?: { code: string; from: string; to: string } | null;
  /** `false`면 선, 표식, 기준선을 빼고 준다. */
  drawings?: boolean;
  /** 사고팔 종목과 기준 종목의 끝난 봉. 순서는 상관없다. */
  candles: Candle[];
  relations?: Relation[] | null;
  orders?: TradeRecord[] | null;
}

export interface Candle {
  code: string;
  /** 봉이 시작한 시각. RFC 3339다. */
  time: string;
  bar_close_time: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  volume: number | null;
  traded_value: number | null;
  prev_close: number | null;
}

/** 시각은 모두 한국 시각의 RFC 3339다. 실패하면 목록은 비고 나머지는 `null`이다. */
export interface Report {
  ok: boolean;
  kind: StrategyKind | null;
  /** 종목이 하나일 때만 적는다. */
  code: string | null;
  interval: string | null;
  /** 판 것만 셈한 수익률. */
  return_pct: number | null;
  trade_count: number | null;
  /** 체결을 흉내 낸 방법. 매매 전략이 아니면 `null`이다. */
  fill_model: "bar" | null;
  /** 손절을 판단한 때. 손절이 없으면 `null`이다. */
  stop_mode: "bar_close" | null;
  plots: (Omit<Plot, "values"> & { code: string; points: { bar_close_time: string; value: number | null }[] })[];
  markers: { code: string; bar_close_time: string; label: string; color: string; shape: Shape; price: number | null }[];
  hlines: { code: string; value: number | null; color: string; panel: string; unit: Unit }[];
  signals: { code: string; bar_close_time: string; name: string }[];
  fills: Fill[];
  unfilled: UnfilledOrder[];
  equity: { bar_close_time: string; value: number }[];
  trace: { bar_close_time: string; conditions: Condition[]; position: Position }[];
  errors: AlchemyError[];
}

interface OrderTerms {
  code: string;
  bar_close_time: string;
  side: Side;
  shares: number;
  order_type: "market" | "limit";
  limit_price: number | null;
  expires_t: string | null;
  ordered_at: string;
  signal_price: number | null;
  conditions: Condition[];
}

export interface Fill extends OrderTerms {
  price: number;
  reason: "strategy" | "stop_loss";
  fee: number;
  tax: number;
  /** 산 것은 `null`이다. */
  profit: number | null;
}

export interface UnfilledOrder extends OrderTerms {
  /** 체결되지 못한 까닭. */
  reason: "first_bar" | "no_price" | "no_cash" | "halted" | "end_of_data" | "expired" | "invalid_price" | "cancelled";
  /** 주문을 낸 까닭. */
  order_reason: "strategy" | "stop_loss";
  /** 호가에 맞지 않는 지정가일 때, 바로 아래와 위의 맞는 가격. */
  near_prices?: [below: number | null, above: number | null];
}

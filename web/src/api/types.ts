/**
 * 화면이 쓰는 값의 모양.
 * 시세 서버의 답은 candles.ts, stocks.ts, orderbook.ts 가 이 모양으로 바꿔 주고,
 * 받을 곳이 아직 없는 값은 화면이 "아직 연결되지 않았어요"로 비워 둔다(client.ts).
 *
 * - 시각은 epoch 초. 화면에서는 언제나 한국 시간으로 보여 준다.
 * - 가격·금액은 원, 수량은 주. `_pct` 는 퍼센트 숫자다(3% 는 3).
 * - 모르는 값은 null 이다. 0 이나 "-" 로 바꿔 보내지 않는다.
 */

export type Epoch = number;
export type Market = 'KOSPI' | 'KOSDAQ';
/** 정규장(09:00~15:30)만 볼지, 장 시작 전과 장 마감 뒤까지(08:00~20:00) 볼지 */
export type Hours = 'regular' | 'all';
/** 분봉. 숫자는 분이다 */
export type MinuteFrame = '1m' | '3m' | '5m' | '10m' | '15m' | '30m' | '60m' | '120m' | '240m';
/** 일·주·월·년 봉. 달력을 따라간다 */
export type PeriodFrame = '1d' | '1w' | '1mo' | '1y';
/** 차트의 봉 하나가 무엇인지. tick 은 체결 하나다 */
export type Timeframe = MinuteFrame | PeriodFrame | 'tick';
export type Side = 'buy' | 'sell';

export interface StockRef {
  symbol: string;
  name: string;
  market: Market;
}

// ---- 상태 ------------------------------------------------------------------

export type Phase = 'pre' | 'nxt_pre' | 'regular' | 'auction' | 'break' | 'after' | 'closed' | 'holiday';

export interface Status {
  /** 화면에 항상 보여 줄 데이터 이름. "수집 데이터" */
  label: string;
  /** 시세 서버가 무엇을 주는지. 1분봉은 언제나 있다. 없는 것은 지어내지 않고 비워 둔다 */
  has: { trades: boolean; book: boolean; index: boolean; news: boolean; filings: boolean };
  now: Epoch;
  /** 시세를 보여 주는 날. 정규장 체결이 저장된 마지막 날이다. */
  day: string;
  days: string[];
  phase: Phase;
  phase_label: string;
  feed: {
    /**
     * live 새 체결이나 봉이 들어오는 중, stale 장중인데 끊겼거나 DB 를 읽지 못함, closed 장이 닫혔거나 시간외라 조용함
     */
    state: 'live' | 'stale' | 'closed';
    last_recv: Epoch | null;
    /** 거래소 체결부터 이 서버가 읽기까지 걸린 시간(초). 봉만 있으면 null 이다 */
    lag_s: number | null;
    poll_ms: number | null;
  };
  /** 시세가 저장된 종목 수 */
  symbols: number;
  ai: 'claude' | 'rules';
  slack: boolean;
}

// ---- 시세 ------------------------------------------------------------------

/** KRX 와 NXT 를 합친 정규장 체결 기준. 아직 체결이 없으면 price 는 전일 종가다. */
export interface Quote extends StockRef {
  price: number | null;
  prev_close: number | null;
  change: number | null;
  change_pct: number | null;
  open: number | null;
  high: number | null;
  low: number | null;
  volume: number;
  value: number;
  /** 체결강도: 매수 체결 수량 ÷ 매도 체결 수량 × 100 */
  strength: number | null;
  market_cap: number;
  /** 마지막 체결이 있던 시각 */
  t: Epoch | null;
  limit: 'upper' | 'lower' | null;
  /** 그날의 상한가와 하한가. 폭을 모르는 날은 둘 다 null 이다 */
  upper_limit: number | null;
  lower_limit: number | null;
}

export interface IndexCard {
  market: Market;
  name: string;
  /** 지수의 값. 받지 못했으면 null */
  level: number | null;
  /** 전일보다 오르내린 정도(%) */
  change_pct: number | null;
  /** 오른, 그대로인, 내린 종목 수. 받는 곳이 없으면 null */
  up: number | null;
  flat: number | null;
  down: number | null;
  /** 거래대금(원). 받는 곳이 없으면 null */
  value: number | null;
  /** [시각, 등락률%]. 받는 곳이 없으면 비어 있다 */
  line: [Epoch, number][];
}
export interface Indices {
  day: string;
  at: Epoch | null;
  items: IndexCard[];
  /** 값을 어떻게 셈했는지 덧붙일 말. 없으면 빈 글 */
  note: string;
}

/** 주가가 움직인 날에 함께 있었던 사실. 원인이라고 말하지 않는다. */
export interface Reason {
  kind: 'company' | 'industry' | 'news';
  /** 기사는 제목만 보고 회사 이야기인지 산업 이야기인지 알 수 없어서 "뉴스"라고만 적는다 */
  label: '회사 이슈' | '산업 이슈' | '뉴스';
  text: string;
  source: 'disclosure' | 'theme' | 'news';
  t: Epoch | null;
  link: string;
}

export type RankSort = 'value' | 'volume' | 'up' | 'down' | 'surge' | 'volume_surge' | 'watch';
export interface RankRow extends Quote {
  rank: number;
  /** 오늘의 등락률을 40칸 안팎으로 줄인 것 */
  spark: number[];
  reason: Reason | null;
  /** 최근 5분 동안의 변화 */
  surge_pct: number | null;
  /** 같은 시각까지의 최근 5거래일 평균 거래량과 견준 배수 */
  volume_ratio: number | null;
  themes: string[];
  watched: boolean;
}
export interface Ranking {
  day: string;
  at: Epoch | null;
  sort: RankSort;
  /** 거르기 전 전체 종목 수 */
  total: number;
  rows: RankRow[];
}

export interface StockDetail extends Quote {
  value_rank: number | null;
  shares: number;
  /** 상장 주식 수를 적은 종목 목록의 날짜. 시세가 없는 종목은 시가총액도 이날의 것이다 */
  shares_day: string;
  /** 저장된 기간 전체의 최고가와 최저가 */
  period: { low: number; high: number; days: number } | null;
  /** 정규장이 끝난 뒤로 마지막으로 체결된 가격. 다음 날 장이 열리기 전까지의 것도 센다. 정규장에는 null 이다 */
  off_hours: { price: number; change_pct: number | null; t: Epoch } | null;
  themes: { name: string; change_pct: number | null; up: number; total: number }[];
  reasons: Reason[];
  volume_ratio: number | null;
  /** 이 종목의 시세를 모으고 있는지 */
  has_data: boolean;
  watched: boolean;
}

/**
 * [봉 시작 시각, 시가, 고가, 저가, 종가, 거래량, 거래대금, 봉이 끝나는 시각]
 * 끝나는 시각은 서버가 주면 그것을 쓰고, 없으면 화면이 계산한다(chart/bars.ts 의 endOf). 팀의 분봉(#57)에서는 time 과 bar_close_time 이다.
 * 주·월·년 봉의 시각은 휴일이어도 월요일과 1일의 09:00 이다. 틱은 같은 초의 체결을 온 순서대로 만분의 1초씩 뒤로 적는다.
 */
export type BarTuple = [Epoch, number, number, number, number, number, number, Epoch?];
export interface Candles {
  symbol: string;
  tf: Timeframe;
  /** 마지막 봉이 속한 날의 전일 종가. 주·월·년 봉에는 없다 */
  prev_close: number | null;
  bars: BarTuple[];
  /** 더 오래된 봉이 있는지 */
  more: boolean;
  /** 주·월·년 봉에만 있다. 마지막 봉에서 지금 보여 주는 거래일을 뺀 나머지. 그날이 기간의 첫 거래일이면 null */
  base: BarTuple | null;
}

export interface TradeTick {
  t: Epoch;
  price: number;
  volume: number;
  side: Side | 'unknown';
  change_pct: number | null;
}
export interface Book {
  symbol: string;
  t: Epoch;
  /** KRX 와 NXT 를 합친 호가. 1호가부터 [가격, 잔량] */
  asks: [number, number][];
  bids: [number, number][];
  total_ask: number;
  total_bid: number;
  /** 정규장(regular)의 호가인지, 그 앞(pre)이나 뒤(after)의 호가인지 */
  session: 'pre' | 'regular' | 'after';
  /** 정규장이 아닐 때 마지막으로 체결된 가격. 정규장에는 null 이고, 지금 가격은 Quote.price 다 */
  price: number | null;
  /** 장 시작 전(pre)의 호가에만 있다. 그때의 시세(Quote)는 아직 앞 거래일의 것이라, 새 날의 등락률과 상한가, 하한가는 이것으로 본다 */
  base: Pick<Quote, 'prev_close' | 'upper_limit' | 'lower_limit'> | null;
}

export interface DailyRow {
  day: string;
  open: number;
  high: number;
  low: number;
  close: number;
  change_pct: number | null;
  volume: number;
  value: number;
}

/** 거래 현황. 수집한 체결로 계산할 수 있는 것만 있다. 투자자별 매매는 수집하지 않는다. */
export interface Flow {
  day: string;
  strength: [Epoch, number][];
  sides: { buy: number; sell: number };
  by_price: { price: number; buy: number; sell: number }[];
  big: TradeTick[];
  daily: DailyRow[];
}

/** 어느 한 순간의 종목 상태. 그때까지 도착한 것만 들어 있다. */
export interface Snapshot {
  at: Epoch;
  quote: Quote;
  book: Book | null;
  trades: TradeTick[];
  volume_ratio: number | null;
}

export interface NewsItem {
  t: Epoch;
  title: string;
  link: string;
  source: string;
}
export interface Disclosure {
  /** 수집기가 받은 시각. DART 목록에는 접수 시각이 없다. */
  t: Epoch;
  day: string;
  rcept_no: string;
  symbol: string;
  name: string;
  title: string;
  filer: string;
  /** 원문의 주소. 모르면 빈 글 */
  link: string;
}

export interface Profile {
  symbol: string;
  /** 우선주는 자료가 보통주 이름으로 나온다. 그때 자료의 주인이고, 자기 자료면 null */
  of: StockRef | null;
  company: { label: string; value: string; link?: string }[];
  /** 최근 연도부터. 값은 원 */
  financials: { period: string; statement: string; account: string; amount: number | null; before: number | null; rcept_no: string }[];
  dividends: { period: string; item: string; value: string }[];
  /** 자료가 없을 때 까닭 */
  note: string;
}

export interface SearchItem extends StockRef {
  price: number | null;
  change_pct: number | null;
  has_data: boolean;
}

export interface Theme {
  name: string;
  note: string;
  change_pct: number | null;
  up: number;
  total: number;
  members: (StockRef & { change_pct: number | null })[];
}

export interface Pipeline {
  day: string;
  days: string[];
  total: {
    trades: number; duplicates: number; got: number; expected: number; missing: number; missing_pct: number; symbols: number;
  } | null;
  /** delay 는 거래소 체결부터 수집기가 받기까지의 초. 거래소 시각이 초에서 잘려서 0~1초가 더 들어 있다 */
  minutes: { t: Epoch; trades: number; peak_per_s: number; delay_p50: number; delay_p99: number }[];
  worst: { symbol: string; name: string; trades: number; duplicates: number; missing: number; missing_pct: number }[];
  tables: { table: string; rows: number; bytes: number | null }[];
  /** 이 서버가 새 체결을 읽는 데 걸린 시간 */
  poll: { ms_p50: number | null; ms_p99: number | null; lag_s_p50: number | null; count: number };
  clients: number;
}

// ---- 언어 ------------------------------------------------------------------

/** start, end 는 UTF-16 오프셋이라 편집기에 그대로 쓴다. */
export interface Span {
  start: number;
  end: number;
  line: number;
  col: number;
  end_line: number;
  end_col: number;
}
export interface TextEdit {
  start: number;
  end: number;
  text: string;
}
export interface Diagnostic {
  code: string;
  severity: 'error' | 'warning';
  message: string;
  hint: string;
  span: Span;
  fixes: { label: string; edits: TextEdit[] }[];
  related: { message: string; span: Span }[];
  /** 이 오류가 걸린 검사. 경고는 null 이다 */
  check: Check['id'] | null;
}
export interface Check {
  id: 'syntax' | 'stock' | 'type' | 'future' | 'order' | 'duplicate' | 'stop_loss' | 'constitution';
  label: string;
  /** null 이면 앞 단계가 실패해 아직 검사하지 못했다 */
  ok: boolean | null;
  detail: string;
}
export interface Chip {
  text: string;
  kind: 'ratio' | 'krw' | 'shares' | 'minutes' | 'bars' | 'number' | 'stock' | 'theme' | 'time' | 'color' | 'text';
  span: Span;
  source: string;
}
export type CardSection = 'stocks' | 'when' | 'buy' | 'sell' | 'guard' | 'chart' | 'signal';
export interface Card {
  id: string;
  section: CardSection;
  parts: (string | Chip)[];
  span: Span;
  watch: string | null;
  remove: TextEdit[];
  /** 다른 조건 안에 든 조건이면 1부터 3까지. 그 조건을 쓰는 카드 바로 앞에 놓인다 */
  depth: number;
}
export interface WatchSpec {
  id: string;
  text: string;
  symbol: string | null;
  per_member: boolean;
  line: number;
}
/** watch 조건만 보는 종목, trade 사고파는 종목 */
export interface StrategySymbol extends StockRef {
  role: 'watch' | 'trade';
}
export interface CompileOut {
  ok: boolean;
  name: string;
  /** 전략이 보는 봉의 길이(분). symbols 와 함께, 손절만 빠진 초안처럼 종목과 봉을 알 수 있으면 오류가 있어도 채운다 */
  interval: number;
  diagnostics: Diagnostic[];
  checks: Check[];
  cards: Card[];
  watches: WatchSpec[];
  symbols: StrategySymbol[];
  /** 사람이 읽는 바이트코드 */
  listing: string;
}

export interface Word {
  name: string;
  kind: 'field' | 'function' | 'action' | 'keyword' | 'object' | 'param' | 'color';
  /**
   * 쓰는 모양. 점 앞에 적힌 말은 이 이름을 쓸 수 있는 자리다. "position(종목).held"의 held 는 position(…) 뒤에서만,
   * "종목.suppliers"의 suppliers 는 종목 뒤에서만 쓴다. "guard "로 시작하면 guard 바로 뒤에 쓰는 한도의 이름이다
   */
  signature: string;
  doc: string;
  type: string;
  /** 팀의 v0 명세에 있는 이름인지 */
  v0: boolean;
  /** 자동완성으로 넣을 글자. ${} 자리는 CodeMirror snippet 형식 */
  snippet: string;
  example: string;
}

/** 값의 단위. ratio 는 0.03 이 3% 다 */
export type Unit = 'price' | 'quantity' | 'money' | 'ratio' | 'number';
/** 코드가 차트에 그린 것. 시각은 모두 전략의 봉이 시작한 시각이고, 그 봉이 끝난 순간에 알게 된 값이다. */
export interface Drawings {
  /** 전략이 보는 봉의 길이(분) */
  interval: number;
  /** pane 이 price 면 봉 위에, own 이면 단위가 같은 아래 칸에 그린다 */
  plots: { id: string; name: string; color: string; pane: 'price' | 'own'; unit: Unit; symbol: string; line: number; points: [Epoch, number | null][] }[];
  hlines: { id: string; name: string; color: string; pane: 'price' | 'own'; unit: Unit; symbols: string[]; value: number; line: number }[];
  /** ranges 는 [시작 봉, 끝 봉] 이고 양끝을 포함한다 */
  highlights: { id: string; name: string; color: string; symbol: string; line: number; ranges: [Epoch, Epoch][] }[];
  marks: { id: string; name: string; color: string; symbol: string; line: number; times: Epoch[] }[];
}

/** 코드를 최근 며칠에 돌려 본 결과. 전략 화면의 차트에 겹쳐 그린다. */
export interface Preview {
  from: Epoch;
  to: Epoch;
  symbols: StrategySymbol[];
  drawings: Drawings;
  orders: Order[];
  trades: Trade[];
  error: string;
}

// ---- 전략과 AI ----------------------------------------------------------------

export interface Strategy {
  id: number;
  name: string;
  source: string;
  created: Epoch;
  updated: Epoch;
  /** 매매 없이 차트만 그리는 코드인지 */
  chart_only: boolean;
  ok: boolean;
  errors: number;
  /** 코드에 종목이 없어서, 켜거나 돌릴 때 종목을 골라야 하는지 */
  needs_stock: boolean;
  /** 켜 둔 모의투자. 꺼져 있으면 null */
  run: RunRow | null;
  /** 켠 뒤에 코드를 고쳐서, 고치기 전 코드로 돌고 있는지. 이름만 바꾼 것은 고친 것이 아니다 */
  run_outdated: boolean;
  last_backtest: { id: number; return_pct: number; trades: number } | null;
}

/** 새 전략을 시작할 때 고르는 예제. 처음 온 사람에게 권하는 것이 맨 앞이다. 문법을 보여 주려고 쓴 것이고 추천하는 매매가 아니다 */
export interface StrategyExample {
  name: string;
  /** 무엇을 보여 주는 예제인지 */
  about: string;
  source: string;
}

export interface ChatTurn {
  role: 'user' | 'assistant';
  text: string;
}
export interface AiStrategyRequest {
  message: string;
  source: string;
  symbol?: string;
  history: ChatTurn[];
  /** 바로 앞의 답이 되물은 것. "2프로 오르면 5주"처럼 짧은 답을 이 물음과 이어 읽는다 */
  asked?: AiStrategyReply['questions'];
}
export interface AiStrategyReply {
  reply: string;
  /** 고친 코드. 바뀐 것이 없으면 null */
  source: string | null;
  /** 새로 생기거나 바뀐 줄 번호(고친 코드 기준) */
  changed: number[];
  /** 빠진 규칙을 되묻는 질문. 고르면 message 로 다시 보낸다 */
  questions: { id: string; text: string; options: { label: string; message: string }[] }[];
  /** 요청 가운데 옮기지 못한 부분 */
  unsupported: string[];
  provider: 'claude' | 'rules';
  compile: CompileOut | null;
}
export interface AskReply {
  blocks: { title: string; lines: { text: string; link?: string; symbol?: string }[] }[];
  provider: 'claude' | 'rules';
  note: string;
}

// ---- 주문과 실행 ----------------------------------------------------------------

export type Origin = 'strategy' | 'take_profit' | 'stop_loss' | 'max_hold' | 'manual';
export type OrderStatus = 'open' | 'filled' | 'partial' | 'cancelled' | 'rejected';

export interface Fill {
  t: Epoch;
  price: number;
  quantity: number;
  /** book 호가로 계산, trade 호가가 없어 직전 체결가로 계산, limit 걸어 둔 가격을 지나간 체결이 있어서 걸어 둔 가격으로 */
  basis: 'book' | 'trade' | 'limit';
}
/** 조건주문의 조건. 체결 가격이 이 가격에 닿으면 주문을 낸다 */
export interface Trigger {
  price: number;
  /** above 이 가격까지 오르면, below 이 가격까지 내리면 */
  when: 'above' | 'below';
}
export interface Order {
  id: number;
  run_id: number | null;
  t: Epoch;
  symbol: string;
  name: string;
  side: Side;
  origin: Origin;
  /** 이 가격까지만 사거나 판다. 직접 낸 시장가 주문은 null 이다. 1% 불리한 데까지 체결된다 */
  limit_price: number | null;
  quantity: number;
  filled: number;
  avg_price: number | null;
  /** 살 때는 신호가 난 봉의 종가, 팔 때는 팔기로 한 순간의 가격. 직접 낸 주문은 null */
  signal_price: number | null;
  status: OrderStatus;
  /** 왜 냈는지, 왜 막혔는지, 왜 덜 체결됐는지 */
  note: string;
  /** 전략 코드의 줄 */
  line: number | null;
  fills: Fill[];
  fee: number;
  tax: number;
  /** 매도일 때 확정 손익 */
  pnl: number | null;
  pnl_pct: number | null;
  /** 조건주문의 조건. t 는 조건이 맞아 주문이 나간 때이고, 아직 기다리면 null 이다. 조건주문이 아니면 통째로 null */
  trigger: (Trigger & { t: Epoch | null }) | null;
  /** 주문을 낸 전략의 이름. 계좌의 주문 목록(`GET /orders`)에만 있다 */
  run_name?: string;
}

/** 샀다가 판 한 번. 백테스트는 산 차례로, 실행은 판 차례로 준다. no 는 산 차례대로 붙인 번호다 */
export interface Trade {
  no: number;
  symbol: string;
  name: string;
  quantity: number;
  buy_t: Epoch;
  buy_price: number;
  /** 신호가 난 봉의 종가. 실제로 산 가격과의 차이가 슬리피지다 */
  signal_price: number;
  sell_t: Epoch | null;
  sell_price: number | null;
  exit: 'take_profit' | 'stop_loss' | 'max_hold' | 'sell' | 'open';
  /** 수수료와 세금을 뺀 손익 */
  pnl: number;
  pnl_pct: number;
  /** 사고팔 때의 수수료와 세금. pnl 에는 이미 빠져 있다 */
  cost: number;
  /** 살 때와 팔 때의 시장 등락률(그 종목이 속한 시장) */
  market_buy_pct: number | null;
  market_sell_pct: number | null;
}

export interface BacktestRequest {
  strategy_id?: number;
  /** strategy_id 대신 저장하지 않은 코드 */
  source?: string;
  name?: string;
  /** 사고팔 종목. 코드에는 종목이 적혀 있지 않아서 여기서 고른다. 10개까지 */
  symbols?: string[];
  /** 코드의 leader 가 가리키는 기준 종목. 쓰지 않는 전략이면 null */
  leader?: string | null;
  from: string;
  to: string;
  cash: number;
  /** 사고팔 때 각각 내는 수수료(%) */
  fee_pct: number;
  /** 팔 때만 내는 세금(%) */
  tax_pct: number;
}
export interface BacktestSummary {
  return_pct: number;
  pnl: number;
  trades: number;
  wins: number;
  win_rate_pct: number | null;
  /** 가장 높았던 때에서 가장 많이 떨어진 폭. 분마다, 그리고 체결될 때마다 본다. 0 이하 */
  mdd_pct: number;
  /**
   * 가장 많이 떨어졌던 때. mdd_pct 가 0 이면 떨어진 적이 없어서 null 이다.
   * mdd_pct 가 0 이 아닌데 null 이면 이 값을 적기 전에 돌린 백테스트라 때를 모른다.
   */
  mdd_t: Epoch | null;
  avg_win_pct: number | null;
  avg_loss_pct: number | null;
  /** 번 돈 ÷ 잃은 돈 */
  profit_factor: number | null;
  fees: number;
  taxes: number;
  /** 신호 가격보다 평균 얼마나 비싸게 샀는지 */
  slippage_pct: number | null;
  days: number;
  blocked: number;
}
export interface BacktestResult {
  summary: BacktestSummary;
  /** 한 줄 요약과 그 근거 */
  line: string;
  facts: string[];
  /** [시각, 평가 금액]. 5분마다 있고, 갖고 있는 종목이 없어 그대로인 동안은 빠진다 */
  equity: [Epoch, number][];
  /** 같은 기간의 [시각, 코스피 누적 등락률%]. 갖고 있는 종목이 없어도 5분마다 있다 */
  index: [Epoch, number][];
  trades: Trade[];
  orders: Order[];
  symbols: StrategySymbol[];
  watches: WatchSpec[];
  /** 조건마다 맞았던 봉의 수. bars 는 판단한 봉의 수다. 종목마다 따로 보는 조건은 하나라도 맞은 봉을 센다 */
  watch_hits: { bars: number; on: Record<string, number> };
  /** 모든 이벤트의 해시. 같은 입력이면 언제나 같다 */
  digest: string;
  notes: string[];
  elapsed_ms: number;
}
export interface Backtest {
  id: number;
  name: string;
  strategy_id: number | null;
  created: Epoch;
  status: 'running' | 'done' | 'failed';
  progress: number;
  error: string;
  request: BacktestRequest;
  source: string;
  result: BacktestResult | null;
}
/** 목록에서는 결과를 요약만 준다 */
export interface BacktestRow {
  id: number;
  name: string;
  strategy_id: number | null;
  created: Epoch;
  status: Backtest['status'];
  progress: number;
  from: string;
  to: string;
  summary: BacktestSummary | null;
}

export interface Light {
  id: string;
  state: boolean | null;
  value: string;
  /** 마지막으로 켜지거나 꺼진 시각 */
  since: Epoch | null;
  members: { symbol: string; name: string; state: boolean | null; value: string }[];
}
export interface RunEvent {
  seq: number;
  t: Epoch;
  kind: 'decision' | 'order' | 'fill' | 'cancel' | 'reject' | 'alert' | 'halt' | 'data' | 'signal';
  symbol: string | null;
  text: string;
  level: 'info' | 'good' | 'warn' | 'bad';
  order_id: number | null;
}

/** 전략 디버거. 하루의 봉마다 한 장이고 화면은 이것만 앞뒤로 넘긴다. */
export interface DebugFrame {
  /** 봉이 닫힌 시각 */
  t: Epoch;
  /** 조건을 판단한 시각(봉이 닫히고 2초 뒤). 그 순간의 호가와 관계는 이 시각으로 읽는다 */
  at: Epoch;
  lights: Omit<Light, 'since'>[];
  position: { quantity: number; avg_price: number; return_pct: number } | null;
  market_pct: Record<Market, number | null>;
  events: RunEvent[];
}
export interface DebugSession {
  backtest_id: number;
  /** 이 거래를 산 날 */
  day: string;
  /** 전략이 보는 봉의 길이(분) */
  interval: number;
  trade: Trade;
  /** 이 거래의 주문 */
  orders: Order[];
  /** 백테스트 기간 동안 이 종목에 낸 모든 주문 */
  period_orders: Order[];
  watches: WatchSpec[];
  symbols: StrategySymbol[];
  source: string;
  frames: DebugFrame[];
  /** 처음 멈출 자리: 매수 직전 */
  start: number;
  /** 위쪽에 놓을 단계. frame 으로 건너뛴다 */
  moments: { frame: number; t: Epoch; title: string; detail: string; kind: 'before' | 'buy' | 'market' | 'sell' }[];
  /** 전략 조건에는 없지만 그때 함께 있었던 사실 */
  findings: { text: string; tone: 'info' | 'warn' }[];
}

export interface RunRequest {
  strategy_id: number;
  mode: 'paper';
  symbol?: string;
  /** 이미 켜 둔 모의투자를 끄고 지금 코드로 다시 켠다. 산 종목과 오늘 쓴 한도는 새 실행이 이어받는다 */
  restart?: boolean;
}
export interface Run {
  id: number;
  strategy_id: number;
  name: string;
  mode: 'paper' | 'replay';
  /** halted 는 거래 헌법이 멈춘 것 */
  status: 'running' | 'paused' | 'stopped' | 'finished' | 'halted';
  status_note: string;
  /** 재생하는 날. 모의투자는 오늘이고, 장이 닫힌 뒤에 시작했으면 다음 거래일이다 */
  day: string;
  /** 재생을 시작한 시각("09:20"). 모의투자는 null */
  start: string | null;
  /** 전략이 보고 있는 시각 */
  clock: Epoch;
  speed: number;
  started: Epoch;
  source: string;
  symbols: StrategySymbol[];
  watches: WatchSpec[];
  lights: Light[];
  /**
   * 마지막으로 판단한 봉이 닫힌 시각과, 그 봉에서 사는 조건이 모두 맞은 종목의 이름. 시작한 뒤로 아직 판단한 봉이 없으면
   * t 가 null 이고, 사지 않는 전략이면 통째로 null 이다. 신호등이 모두 켜져도 한 종목에서 다 맞은 것이 아닐 수 있다
   */
  met: { t: Epoch | null; names: string[] } | null;
  orders: Order[];
  events: RunEvent[];
  trades: Trade[];
  drawings: Drawings;
  account: Account;
  market_pct: Record<Market, number | null>;
  /** 그날 09:00부터 clock 까지 1분마다의 [시각, 코스피 등락률%]. 뒤로는 RunPatch.market_pct 를 이어 붙인다 */
  market: [Epoch, number][];
}
/** 목록에서는 요약만 준다 */
export interface RunRow {
  id: number;
  strategy_id: number;
  name: string;
  mode: Run['mode'];
  status: Run['status'];
  status_note: string;
  day: string;
  clock: Epoch;
  started: Epoch;
  /** 사고팔기를 마친 거래 수 */
  trades: number;
  /** 이 실행이 사고판 것과 갖고 있는 것만 더한 손익 */
  pnl: number;
}

export interface Position {
  symbol: string;
  name: string;
  quantity: number;
  avg_price: number;
  price: number;
  /** 지금 가격에 팔았을 때 수수료와 세금을 빼고 받는 돈 */
  value: number;
  pnl: number;
  pnl_pct: number;
  run_id: number | null;
  run_name: string;
  opened_at: Epoch;
}
export interface Account {
  initial: number;
  cash: number;
  /** 보유 종목의 value 를 더한 것 */
  value: number;
  /** cash + value */
  equity: number;
  pnl: number;
  pnl_pct: number;
  day_pnl: number;
  day_pnl_pct: number;
  day_buy: number;
  positions: Position[];
}
export interface OrderRequest {
  symbol: string;
  side: Side;
  quantity: number;
  /** 비우면 시장가 */
  limit_price?: number | null;
  /** 주면 조건주문이다. 조건이 맞을 때까지 돈과 주식을 묶지 않고, 15:20까지 맞지 않으면 거둔다 */
  trigger?: Trigger | null;
}
/** 정정. 기다리는 주문을 보낸 값으로 통째로 바꾼다 */
export interface OrderChange {
  /** 이미 체결된 것까지 합한 전체 수량 */
  quantity: number;
  /** 비우면 시장가 */
  limit_price?: number | null;
  /** 조건을 기다리는 주문이면 새 조건을 꼭 보내고, 아니면 보내지 않는다 */
  trigger?: Trigger | null;
}

export interface Constitution {
  rules: {
    id: 'daily_buy_limit' | 'daily_loss_limit' | 'max_order_amount' | 'max_weight_pct' | 'repeat_window_min';
    label: string;
    effect: string;
    unit: '원' | '%' | '분';
    value: number;
    /** 다음 거래일부터 적용될 값 */
    pending: number | null;
    /** 오늘 쓴 양. 셀 수 없는 규칙은 null */
    used: number | null;
  }[];
  pending_from: string | null;
  halted: boolean;
  halted_note: string;
}

export interface Alert {
  id: number;
  t: Epoch;
  level: 'info' | 'good' | 'warn' | 'bad';
  title: string;
  text: string;
  link: string;
  read: boolean;
}

export interface GalleryItem {
  id: number;
  title: string;
  author: string;
  description: string;
  source: string;
  created: Epoch;
  /** 공유하면서 뺀 문장의 수: 매매 규칙과, 가진 종목이나 산 가격을 보는 그림. 무엇이었는지는 공유하지 않는다 */
  removed: number;
}

// ---- 지식 그래프 ------------------------------------------------------------------

export interface GraphNode {
  id: string;
  kind: 'stock' | 'theme' | 'event' | 'market';
  name: string;
  symbol: string | null;
  change_pct: number | null;
  t: Epoch | null;
  link: string;
}
export interface GraphEdge {
  id: string;
  from: string;
  to: string;
  kind: 'supplies' | 'theme' | 'event' | 'market';
  label: string;
  /** 출처. 사람이 확인하지 않은 관계는 verified 가 false 다 */
  source: string;
  link: string;
  checked: string;
  since: string;
  verified: boolean;
}
export interface Graph {
  center: string;
  at: Epoch;
  nodes: GraphNode[];
  edges: GraphEdge[];
  /** 납품 관계가 많아서 그림에서는 빼는 종목의 id. 점과 선은 위에 모두 있고, 목록에는 그대로 나온다 */
  folded: string[];
  note: string;
  /** 공시에 적힌 말로 계약을 묶은 것. 서버가 주지 않으면 없다 */
  keywords?: GraphKeyword[];
  /** 하루 등락률이 비슷했는지 잰 기록. 서버가 주지 않았거나 쓸 점수가 없으면 null 이다 */
  moves?: GraphMoves | null;
}
/** 키워드 하나에 든 계약들 */
export interface GraphKeyword {
  name: string;
  contracts: { from: string; to: string; content: string | null; link: string; since: string }[];
}
export interface GraphMoves {
  /** 이 점수를 쓰기 시작한 날. 그 전날까지의 주가로 계산했다 */
  started_on: string;
  /** 계산에 쓴 거래일 수 */
  window_days: number;
  /** 등락이 비슷했다고 보는 기준 */
  threshold: number;
  pairs: GraphPair[];
}
/** 가운데 회사와 다른 회사 하나가 함께 움직인 기록. 모르는 값은 null 이다 */
export interface GraphPair {
  from: string;
  to: string;
  score: number | null;
  /** 가운데 회사가 3% 이상 오른 날 가운데 상대도 시장 평균보다 더 오른 날 */
  hit_days: string[] | null;
  /** 그 가운데 상대는 그러지 못한 날 */
  miss_days: string[] | null;
}
/** 앞 종목이 급히 오른 뒤 뒤 종목이 따라 올랐는지 센 기록 */
export interface EdgeHistory {
  from: StockRef;
  to: StockRef;
  rule: { leader_pct: number; follow_pct: number; within_min: number };
  days: number;
  events: number;
  followed: number;
  median_delay_s: number | null;
  rows: {
    day: string;
    t: Epoch;
    leader_pct: number;
    followed: boolean;
    delay_s: number | null;
    best_pct: number;
    leader_close_pct: number | null;
    follower_close_pct: number | null;
    market_pct: number | null;
  }[];
  /** 앞 종목이 크게 올랐지만 끝까지 지켜볼 수 없어서 세지 않은 날과 그 까닭. 없으면 빈 글. note 에도 들어 있다 */
  left_out: string;
  note: string;
}

// ---- 커뮤니티 -----------------------------------------------------------------

/** 종목에 대한 의견 하나. 글자만 담는다 */
export interface Post {
  id: number;
  symbol: string;
  /** 글쓴이가 적은 이름. 로그인이 없어서 같은 이름이 여럿일 수 있다 */
  name: string;
  text: string;
  t: Epoch;
  likes: number;
  /** 달린 댓글의 수 */
  comments: number;
  /** 이 브라우저에서 좋아요를 눌렀는지 */
  liked: boolean;
  /** 이 브라우저에서 쓴 글인지. 내 글만 지울 수 있다 */
  mine: boolean;
}
export interface Posts {
  posts: Post[];
  /** 이 종목의 글 전부. posts 보다 많으면 더 있다 */
  total: number;
}
export interface Comment {
  id: number;
  post_id: number;
  name: string;
  text: string;
  t: Epoch;
  mine: boolean;
}

// ---- WebSocket ----------------------------------------------------------------

/**
 * 보낼 때: {"op":"sub"|"unsub","ch":[채널…]}
 * 받을 때: [{"ch":채널,"d":값}, …]
 */
export interface Channels {
  status: Status;
  index: Indices;
  /** 화면에 보이는 행의 시세만 고치는 데 쓴다 */
  [quote: `quote:${string}`]: Quote;
  [candle: `candle:${string}:${string}`]: { bar: BarTuple };
  [trades: `trades:${string}`]: TradeTick[];
  [book: `book:${string}`]: Book;
  [run: `run:${string}`]: RunPatch;
  /** 켜 둔 모의투자 전부. 켜고 끄거나 상태와 손익이 바뀔 때마다 온다 */
  runs: RunRow[];
  account: Account;
  alerts: Alert;
  /** 이 종목의 글, 댓글, 좋아요가 바뀌었다. 화면은 REST 로 다시 읽는다 */
  [posts: `posts:${string}`]: { rev: number };
}

/** 실행 중에 바뀐 것만 보낸다. 목록은 새로 생긴 것, orders 는 바뀐 주문 전체다. */
export interface RunPatch {
  clock: Epoch;
  status: Run['status'];
  status_note: string;
  speed: number;
  bars?: { symbol: string; bar: BarTuple }[];
  market_pct?: Record<Market, number | null>;
  lights?: Light[];
  met?: Run['met'];
  events?: RunEvent[];
  orders?: Order[];
  trades?: Trade[];
  drawings?: Drawings;
  account?: Account;
  /** 되감았을 때. 화면은 전부 다시 읽는다 */
  reload?: boolean;
}

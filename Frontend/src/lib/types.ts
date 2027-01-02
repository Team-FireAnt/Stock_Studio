// 서버와 주고받는 모양. 화면 명세 8장과 docs/interfaces.md를 옮겨 적었다.
// 없음은 [], 모름은 null이다(FE-JSON-11). 시각은 Unix 초, 비율은 %다.

export type Interval =
  | "1m" | "3m" | "5m" | "10m" | "15m" | "30m" | "60m" | "120m" | "240m"
  | "1d" | "1w" | "1mo" | "1y";
export type ChartInterval = Interval | "tick";
export type Market = "KOSPI" | "KOSDAQ";
export type Side = "buy" | "sell";
export type Session = "pre" | "regular" | "after";

export interface Table<Row extends unknown[] = unknown[]> {
  columns: string[];
  rows: Row[];
}

export type BarRow = [
  t: number, open: number, high: number, low: number, close: number,
  volume: number, value: number, session: Session | null, prevClose: number | null,
];
export interface BarsAnswer extends Table<BarRow> {
  code: string;
  interval: Interval;
  more: boolean;
  cum_volume: number | null;
}

export type TickRow = [
  code: string, t: number, price: number, volume: number, cumVolume: number,
  side: "buy" | "sell" | "unknown", exchange: string,
];
export interface TicksAnswer extends Table<TickRow> {
  more: boolean;
}

export interface Orderbook {
  code: string;
  t: number | null;
  asks: [number, number][] | null;
  bids: [number, number][] | null;
  total_ask: number | null;
  total_bid: number | null;
}

export interface Stock {
  code: string;
  name: string;
  market: Market;
  price: number | null;
  prev_close: number | null;
  change_pct: number | null;
  volume: number | null;
  value: number | null;
  t: number | null;
}

export interface StockDetail extends Stock {
  open: number | null;
  high: number | null;
  low: number | null;
  upper_limit: number | null;
  lower_limit: number | null;
  prev_volume: number | null;
  high_52w: number | null;
  low_52w: number | null;
  market_cap: number | null;
  listed_shares: number | null;
  company: {
    sector: string | null; summary: string | null; founded: string | null;
    ceo: string | null; homepage: string | null;
  } | null;
  themes: { id: string; name: string }[] | null;
}

export type RankingBy = "value" | "volume" | "rise" | "fall" | "surge" | "volume_surge" | "codes";
export interface RankingRow extends Stock {
  rank: number;
  spark: number[] | null;
  surge_pct: number | null;
  volume_ratio: number | null;
  today: { count: number; title?: string; link?: string; t?: number } | null;
}
export interface RankingAnswer {
  t: number | null;
  by: RankingBy;
  total: number;
  rows: RankingRow[];
}

export interface Theme {
  id: string; name: string; change_pct: number | null;
  up: number; down: number; flat: number; value: number | null; codes: string[];
}
export interface ThemesAnswer { t: number | null; themes: Theme[] | null }

export interface IndexValue {
  name: string; value: number | null; change_pct: number | null; t: number | null;
  change?: number | null; up?: number | null; down?: number | null; flat?: number | null;
  value_traded?: number | null; spark?: [number, number][] | null;
}

export interface MarketState {
  t: number;
  day: string;
  is_today: boolean;
  session: "pre" | "regular" | "after" | "closed";
  holiday: string | null;
  next_open_t: number | null;
  last_tick_t: number | null;
  source: "sample" | "live";
}

export interface TradeStats {
  code: string; day: string; cum_volume: number;
  by_price: Table<[price: number, buy: number, sell: number, unknown: number]>;
  by_minute: Table<[t: number, buy: number, sell: number]>;
}

export interface Flow {
  code: string; day: string;
  investors: { who: string; buy: number; sell: number; net: number }[] | null;
  sides: { buy: number; sell: number; unknown: number } | null;
  by_half_hour: Table<[t: number, buy: number, sell: number]> | null;
}

export interface NewsItem { t: number; title: string; press?: string | null; link: string | null }
export interface NewsAnswer { items: NewsItem[] | null; more: boolean; known_from: number | null }

export interface DataStatus {
  day: string; t: number; live: boolean;
  totals: {
    ticks: number; orderbooks: number; symbols: number; active_symbols: number;
    stored_ticks: number; minute_bars: number; minute_ready: boolean;
  };
  by_minute: Table<[t: number, ticks: number, orderbooks: number]>;
  gaps: { code: string; name: string; from_t: number; to_t: number; missing_volume: number; state: "open" | "filled" | "later" }[] | null;
  symbols: Table<[code: string, name: string, ticks: number, firstT: number | null, lastT: number | null, cumVolume: number | null, barVolume: number | null, state: "ok" | "gap" | "quiet"]>;
}

// 지식 그래프. 관계 명세 10.2의 JSON 그대로다. 모르는 값은 null이고, 찾아봤는데 없으면 빈 목록이나 0이다.
export type NodeType = "company" | "event" | "issue" | "theme";
/** `id`는 `company:990010`, `event:77`, `issue:5`, `theme:T01`. 해외나 비상장 회사는 `company:x12`다. */
export interface GraphNode { id: string; type: NodeType; name: string | null }
export interface GraphEdge {
  from: string; to: string; kind: string; directed: boolean; label: string | null; strength: number | null;
  source: string | null; link: string | null; since: string | null;
}
export interface EventSource { type: string; title: string; press: string | null; link: string | null; time: string }
export interface CompanyDetail { code: string | null; recent_event_count: number | null }
export interface IssueDetail { started_on: string | null; last_news_at: string | null; articles_by_day: { day: string; count: number | null }[] | null }
export interface EventDetail {
  kind: string | null; stage: string | null; checked: boolean | null; checked_by: string | null; known_at: string | null;
  article_count: number | null; usual_ratio: number | null; sources: EventSource[] | null;
}
export interface ThemeDetail { average_change: number | null; risen_percent: number | null; source: string | null }
interface Center<T extends NodeType, D> { id: string; type: T; name: string | null; detail: D | null }
export type GraphCenter = Center<"company", CompanyDetail> | Center<"issue", IssueDetail> | Center<"event", EventDetail> | Center<"theme", ThemeDetail>;
export interface Graph { at: string; center: GraphCenter; nodes: GraphNode[] | null; edges: GraphEdge[] | null; counts: Record<string, number | null> | null }
/** 디버거가 거래를 열 때 한 번 받는 목록. 관계 명세 10.3의 JSON 그대로다. */
export interface PastNode extends GraphNode { stage?: string | null }
export type PastEdge = Pick<GraphEdge, "from" | "to" | "kind" | "strength">;
export interface GraphChange { no: number; at: string; do: "add" | "update" | "remove"; edge?: PastEdge; node?: PastNode }
export interface GraphChanges { start: { nodes: PastNode[] | null; edges: PastEdge[] | null }; changes: GraphChange[] | null }

// 위의 JSON에 없는 계약, 공시의 말, 함께 움직인 날
export interface Contract { from: string; to: string; content: string | null; link: string | null; since: string | null }
export interface MovementPair { from: string; to: string; score: number | null; hit_days: string[]; miss_days: string[] }
export interface Relations {
  center: string;
  contracts: Contract[] | null;
  keywords: { name: string; contracts: Contract[] }[] | null;
  co_movement: { started_on: string | null; window_days: number; threshold: number; pairs: MovementPair[] } | null;
}
export interface RelationSpan { known_at: number; suppliers: string[] | null; customers: string[] | null }
export interface RelationHistory { code: string; relations: RelationSpan[] }

// 코드 검사와 VM
export interface CodeRange { line: number; column: number; end_line: number; end_column: number }
export interface CodeError extends CodeRange { type: string; message: string }
export interface CardValue extends CodeRange { text: string; unit: string }
export interface ConditionCard {
  kind: "buy" | "sell" | "stop_loss" | string;
  text: string;
  values: CardValue[];
  [extra: string]: unknown;
}
export interface CheckResult {
  ok: boolean;
  interval: string | null;
  kind: "chart" | "trade" | null;
  required_fields: string[];
  requirements: { leader: boolean; relations: boolean; ticks: boolean; fills: boolean };
  leader: (CodeRange & { code: string }) | null;
  warmup_bars: number;
  warmup_capped: boolean;
  warmup_from_day_start: boolean;
  cards: ConditionCard[];
  unsupported_modes: unknown[];
  errors: CodeError[];
}
export interface PlotLine { name: string; color: string; panel: string; unit: string; values: Float64Array }
export interface ChartMarker { t: number; label: string; color: string; shape: "circle" | "star" | "up" | "down"; price: number | null }
export interface HorizontalLine { value: number; color: string; panel: string; unit: string }
export interface PreviewFill { t: number; side: Side; shares: number; price: number }
export interface ConditionValue {
  text: string; left: number | null; right: number | null; unit: string; passed: boolean | null;
}
export interface Evaluated {
  ok: boolean;
  plots: PlotLine[];
  markers: ChartMarker[];
  hlines: HorizontalLine[];
  /** 이 코드가 낸 주문. 백테스트 결과의 `orders`와 같은 모양이다. `filled_t`가 있는 것이 체결된 것이다(#169). */
  orders?: StrategyOrder[];
  /** `orders`를 주기 전의 VM이 주던 체결. 새 VM이 `Develop`에 들어오면 지운다. */
  fills?: PreviewFill[];
  conditions: ConditionValue[];
  position: { shares: number; avg_entry_price: number | null; return_pct: number | null } | null;
  errors: CodeError[];
}

// 전략
export interface Strategy { id: number; name: string; source: string; created: number; updated: number }
export interface StrategyExample { id: string; name: string; description: string; kind: "chart" | "trade"; source: string }

// 백테스트
export interface BacktestRequest {
  strategy_id: number | null; source: string; codes: string[]; from: string; to: string;
  cash: number; fee_pct: number; tax_pct: number; equity_interval?: string;
}
export interface BacktestSummary {
  return_pct: number | null; pnl: number; trade_count: number; closed: number; wins: number;
  win_rate_pct: number | null; mdd_pct: number | null; mdd_t: number | null;
  avg_win_pct: number | null; avg_loss_pct: number | null; profit_factor: number | null;
  fees: number; taxes: number; slippage_pct: number | null; days: number; blocked: number;
}
export type ExitReason = "take_profit" | "stop_loss" | "max_hold" | "sell" | "open";
export interface Trade {
  no: number; code: string; shares: number;
  buy_t: number; buy_price: number; sell_t: number | null; sell_price: number | null;
  exit: ExitReason; pnl: number | null; pnl_pct: number | null; cost: number | null;
  market_buy_pct: number | null; market_sell_pct: number | null;
}
export interface StrategyOrder {
  id?: number | string; live_id?: string | null; strategy_name?: string | null;
  code: string; side: Side; shares: number; reason: "strategy" | "stop_loss";
  order_type: "market" | "limit"; limit_price: number | null; expires_t: number | null;
  ordered_t: number; signal_price: number | null; filled_t: number | null; price: number | null;
  fee: number | null; tax: number | null; unfilled: string | null; trade_no: number | null;
  conditions: ConditionValue[];
  /** 켜 둔 전략이 판단할 때까지 그 봉에 빠진 체결이 있었다. 백테스트에는 없다. */
  had_gap?: boolean;
  /** 지정가가 호가 단위에 맞지 않았을 때, 바로 아래와 위의 맞는 가격. */
  near_prices?: (number | null)[];
}
export interface BacktestResult {
  interval: Interval;
  leader: string | null;
  symbols: { code: string; name: string; market: Market }[];
  summary: BacktestSummary;
  equity: Table<[t: number, value: number]>;
  index: Table<[t: number, changePct: number]> | null;
  trades: Trade[];
  orders: StrategyOrder[];
  condition_hits: { bars: number; conditions: { text: string; hits: number }[] } | null;
  elapsed_ms: number;
  skipped_days?: string[];
  notes?: string[];
}
export interface Backtest<Result = BacktestResult> {
  id: number; name: string; created: number;
  status: "running" | "done" | "failed";
  progress: number;
  queue_ahead?: number | null;
  error: string | null;
  request: BacktestRequest;
  result: Result | null;
}
export type BacktestListItem = Backtest<{ summary: BacktestSummary }>;

// 켜 둔 매매 전략
export interface LiveStrategy {
  id: string; name: string; state: "on" | "off" | "error";
  started_t: number; ended_t?: number | null; judged_t: number | null;
  no_data_since: number | null; ended: string | null;
  request: { strategy_id: number | null; source: string; codes: string[]; fee_pct: number; tax_pct: number };
  conditions: (ConditionValue & { code: string })[];
  pending_orders: StrategyOrder[];
  /** 전략을 돌리는 프로그램이 멈췄을 때의 문장. 이때 `no_data_since`도 온다. */
  errors: string[];
}
export interface LiveReport {
  holdings: Holding[];
  trades: Trade[];
  equity: Table<[t: number, value: number]>;
  /** 보유 주식의 지금 가격을 모르면 손익도 모른다. */
  summary: Omit<BacktestSummary, "pnl"> & { pnl: number | null };
  runs: LiveStrategy[];
}

// 계좌와 주문
export interface Holding {
  code: string; name: string; shares: number; orderable_shares: number;
  avg_price: number; price: number | null; value: number | null;
  pnl: number | null; pnl_pct: number | null; weight_pct: number | null;
}
export interface Account {
  kind: "mock" | "real"; broker: string | null; t: number;
  start_cash: number | null; cash: number; orderable_cash: number;
  stock_value: number | null; total: number | null;
  pnl: { today: number | null; unrealized: number | null; realized: number | null };
  holdings: Holding[];
}
export type OrderStatus = "armed" | "waiting" | "partial" | "filled" | "cancelled" | "rejected";
export interface Order {
  id: number; code: string; name: string; side: Side; order_type: "market" | "limit";
  limit_price: number | null; trigger_price: number | null;
  shares: number; filled_shares: number; avg_price: number | null;
  status: OrderStatus; ordered_t: number; updated_t: number; filled_t: number | null;
  fee: number; tax: number; fills: { t: number; price: number; shares: number }[];
  source: "user" | "strategy"; strategy_name: string | null; live_id: string | null;
  account: "mock" | "real"; reason: string | null;
}
export interface OrderRequest {
  code: string; side: Side; order_type: "market" | "limit";
  limit_price: number | null; shares: number; trigger_price: number | null;
}
export interface Limits {
  daily_buy: number | null; daily_loss: number | null; order_amount: number | null;
  stock_weight_pct: number | null; repeat_seconds: number | null;
}
export interface Constitution {
  limits: Limits;
  pending: { limits: Partial<Limits>; from: string } | null;
  used: { daily_buy: number; daily_loss: number };
  blocked: { t: number; code: string; name: string; shares: number; price: number | null; rule: string; message: string; source: "user" | "strategy" }[];
}
export interface Connection {
  kind: "mock" | "real"; broker: string | null; connected_t: number | null;
  brokers: { id: string; name: string; available?: boolean; note?: string | null; fields: { key: string; label: string; secret: boolean }[] }[];
}

export interface Alert {
  id: number; t: number; kind: string; title: string; body: string; link: string | null; read: boolean;
}
export interface SharedPost {
  id: number; title: string; description: string; author: string; created: number; mine: boolean;
  kind: "trade" | "chart"; source: string;
  performance: {
    from: string; to: string; codes: string[]; return_pct: number | null;
    win_rate_pct: number | null; mdd_pct: number | null; trade_count: number;
  } | null;
}
export interface CommunityPost {
  id: number; code: string; author: string; text: string; t: number;
  likes: number; comments: number; liked: boolean; mine: boolean;
}
export interface CommunityComment { id: number; author: string; text: string; t: number; mine: boolean }
export interface User { id: number; email: string; nickname: string; created: number }

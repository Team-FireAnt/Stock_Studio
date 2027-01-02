import { MAX_BAR_WIDTH } from "@/chart/scale";
import type { TradeDot } from "@/chart/model";
import { Bars } from "@/lib/bars";
import { dayOf, dayStart, shortDay } from "@/lib/clock";
import { number } from "@/lib/format";
import type { BacktestResult, StrategyOrder, Trade } from "@/lib/types";

// 백테스트의 결과를 그림과 표에 쓸 모양으로 바꾼다. 화면을 모르는 계산만 둔다.

/** 자산 곡선을 받는 간격(FE-BT-07). 산 순간과 판 순간이 그대로 보이게 1분으로 받는다. */
export const EQUITY_INTERVAL = "1m";
const FILL_BAR_SECONDS = 60;
const MINUTES: Record<string, 1 | 5 | 30> = { "1m": 1, "5m": 5, "30m": 30 };
/** 그 결과를 돌릴 때 고른 간격(분). 간격을 적지 않은 옛 결과는 5분이다. */
export const equityMinutes = (interval: string | undefined): 1 | 5 | 30 => MINUTES[interval ?? "5m"] ?? 5;
/** 종목 차트(1분봉)를 가장 크게 확대했을 때와 같은 시간이 보이는 너비(FE-BT-09). */
export const equityBarWidth = (minutes: number): number => MAX_BAR_WIDTH * minutes;

export interface Curve {
  /** 시작 금액에 견준 수익률(%). */
  bars: Bars;
  /** 평가 금액(원). */
  values: Float64Array;
  /** 앞선 최고 금액에서 얼마나 내려왔는지(%). 0이거나 0보다 작다. */
  drawdown: Float64Array;
  /** 같은 때의 코스피 등락률(%). 모르면 NaN. */
  index: Float64Array | null;
}

export function curveOf(result: BacktestResult, cash: number): Curve {
  const rows = result.equity.rows;
  const values = Float64Array.from(rows, (row) => row[1]);
  const drawdown = new Float64Array(rows.length);
  let peak = cash;
  values.forEach((value, index) => {
    peak = Math.max(peak, value);
    drawdown[index] = peak > 0 ? ((value - peak) / peak) * 100 : 0;
  });
  const bars = Bars.from(rows.map(([t, value]) => {
    const change = ((value - cash) / cash) * 100;
    return [t, change, change, change, change, 0, 0, null, null];
  }));
  return { bars, values, drawdown, index: result.index?.rows.length ? alignIndex(rows.map((row) => row[0]), result.index.rows) : null };
}

/** 자산 곡선의 때마다 그때까지의 마지막 지수 값을 고른다. */
function alignIndex(times: number[], rows: [t: number, change: number][]): Float64Array {
  const out = new Float64Array(times.length).fill(NaN);
  let place = -1;
  times.forEach((t, index) => {
    while (place + 1 < rows.length && rows[place + 1][0] <= t) place += 1;
    if (place >= 0) out[index] = rows[place][1];
  });
  return out;
}

/** 마지막 `days`거래일에 드는 점의 수(FE-BT-06). */
export function lastDays(times: Float64Array, length: number, days: number): number {
  let seen = 0;
  let day = "";
  for (let index = length - 1; index >= 0; index -= 1) {
    const here = dayOf(times[index] - 1); // 자정에 끝나는 봉은 앞날의 것이다
    if (here === day) continue;
    day = here;
    seen += 1;
    if (seen > days) return length - 1 - index;
  }
  return length;
}

export type Fill = StrategyOrder & { filled_t: number; price: number };

/**
 * 체결된 주문. 거래 하나는 판 것 하나라서 산 횟수와 다를 수 있다. 나눠 사거나 나눠 팔기 때문이다.
 * 사고판 횟수와 점은 거래가 아니라 이것으로 센다(FE-BT-05).
 */
export function fillsOf(orders: StrategyOrder[]): Fill[] {
  return orders.filter((order): order is Fill => order.filled_t !== null && order.price !== null);
}

/** 산 횟수와 판 횟수. */
export function countFills(fills: Fill[]): { buys: number; sells: number } {
  const buys = fills.filter((fill) => fill.side === "buy").length;
  return { buys, sells: fills.length - buys };
}

/**
 * 체결이 든 거래의 번호를 찾는 함수를 만든다. 판 것은 거래 하나에 들고, 산 것은 나눠 팔면 여러 거래에 든다.
 * 여럿이면 고른 거래의 번호를, 고른 거래가 거기에 없으면 가장 먼저 판 것의 번호를 준다. 든 거래가 없으면 null이다.
 *
 * 한 종목의 거래는 처음 산 때가 같은 것끼리 묶이고, 묶음의 시간은 겹치지 않는다. 그래서 묶음과 그 안의 자리를 바로 찾는다.
 * 체결마다 거래를 모두 훑으면 수만 번 거래한 결과에서 화면이 수십 초 멈춘다.
 */
function tradeFinder(trades: Trade[], picked: number | null): (fill: Fill) => number | null {
  const numbers = new Set(trades.map((trade) => trade.no));
  const chosen = trades.find((trade) => trade.no === picked);
  const holdings = new Map<string, Trade[][]>();
  for (const trade of [...trades].sort((a, b) => a.buy_t - b.buy_t || (a.sell_t ?? Infinity) - (b.sell_t ?? Infinity) || a.no - b.no)) {
    const before = holdings.get(trade.code);
    if (!before) holdings.set(trade.code, [[trade]]);
    else if (before.at(-1)![0].buy_t === trade.buy_t) before.at(-1)!.push(trade);
    else before.push([trade]);
  }
  return ({ code, side, filled_t: t, trade_no }) => {
    if (side === "sell") return trade_no !== null && numbers.has(trade_no) ? trade_no : null;
    const all = holdings.get(code) ?? [];
    const holding = all[firstWhere(all, (group) => group[0].buy_t > t) - 1]; // 다 판 봉에서 다시 샀으면 새로 시작한 묶음이다
    if (!holding) return null;
    const includes = (trade: Trade) => trade.sell_t === null || trade.sell_t >= t;
    if (chosen && chosen.code === code && chosen.buy_t === holding[0].buy_t && includes(chosen)) return chosen.no;
    return holding[firstWhere(holding, includes)]?.no ?? null;
  };
}

/** 어느 자리부터 끝까지 `test`가 맞는 목록에서 그 자리를 찾는다. 맞는 것이 없으면 목록의 길이다. */
function firstWhere<Row>(rows: Row[], test: (row: Row) => boolean): number {
  let low = 0;
  let high = rows.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (test(rows[middle])) high = middle;
    else low = middle + 1;
  }
  return low;
}

export interface DayRow { day: string; value: number; change: number; change_pct: number; return_pct: number; index_pct: number | null; buys: number; sells: number }

/** 날짜별 표(FE-BT-10). */
export function dailyRows(result: BacktestResult, cash: number): DayRow[] {
  const curve = curveOf(result, cash);
  const { bars, values, index } = curve;
  const ends: number[] = [];
  for (let at = 0; at < bars.length; at += 1) {
    if (at === bars.length - 1 || dayOf(bars.t[at] - 1) !== dayOf(bars.t[at + 1] - 1)) ends.push(at);
  }
  const counts = new Map<string, { buys: number; sells: number }>();
  for (const fill of fillsOf(result.orders)) {
    const day = dayOf(fill.filled_t - 1);
    const entry = counts.get(day) ?? { buys: 0, sells: 0 };
    entry[fill.side === "buy" ? "buys" : "sells"] += 1;
    counts.set(day, entry);
  }
  let before = cash;
  let indexBefore = 0;
  return ends.map((at) => {
    const day = dayOf(bars.t[at] - 1);
    const value = values[at];
    const known = index && !Number.isNaN(index[at]) ? index[at] : null;
    const row: DayRow = {
      day, value, change: value - before, change_pct: before ? ((value - before) / before) * 100 : 0, return_pct: bars.close[at],
      index_pct: known === null ? null : ((1 + known / 100) / (1 + indexBefore / 100) - 1) * 100, ...(counts.get(day) ?? { buys: 0, sells: 0 }),
    };
    before = value;
    if (known !== null) indexBefore = known;
    return row;
  });
}

/** 체결마다 점 하나. 누르면 그 체결이 든 거래를 고른다. `onLine`이면 선 위에, 아니면 체결 가격에 찍는다. */
/**
 * 사고판 점. `filled_t`는 체결된 1분봉이 끝난 때이고 체결은 그 봉의 시가에 된다.
 * 자산 곡선에서는 그 봉이 시작한 때의 값, 곧 체결되기 직전의 평가 금액 위에 찍는다.
 * 봉이 끝난 때의 값에 찍으면 그 1분 동안 움직인 것이 사기 전에 움직인 것처럼 보인다.
 */
export function dotsOf(fills: Fill[], trades: Trade[], picked: number | null, onLine: boolean, name: (code: string) => string): TradeDot[] {
  const find = tradeFinder(trades, picked);
  return fills.flatMap((fill, index) => {
    const no = find(fill);
    if (no === null) return [];
    return [{
      id: `${no}:${fill.side}:${index}`, t: onLine ? fill.filled_t - FILL_BAR_SECONDS : fill.filled_t, side: fill.side, price: onLine ? null : fill.price, picked: no === picked,
      title: `${onLine ? `${name(fill.code)} ` : ""}${number(fill.price)}원에 ${number(fill.shares)}주 ${fill.side === "buy" ? "매수" : "매도"}`,
    }];
  });
}
/**
 * 종가를 이은 선 차트에 찍을 때 쓴다. 체결은 1분봉의 시가에 되고 그 값은 바로 앞 봉의 종가와 거의 같으므로,
 * 점을 한 봉 앞에 두어야 선 위에 온다. 봉 차트에서는 쓰지 않는다.
 */
export const atFillOpen = (dots: TradeDot[]): TradeDot[] => dots.map((dot) => ({ ...dot, t: dot.t - FILL_BAR_SECONDS }));
export const tradeOfDot = (id: string): number => Number(id.split(":")[0]);
/** 점이 가리키는 체결이 `dotsOf`에 넘긴 `fills`의 몇 번째인지. */
export const fillOfDot = (id: string): number => Number(id.split(":")[2]);

/** 처음에 고를 거래. 가장 크게 잃은 거래이고, 없으면 첫 거래다. */
export function worstTrade(trades: Trade[]): Trade | null {
  let worst: Trade | null = null;
  for (const trade of trades) if (trade.pnl !== null && (worst === null || trade.pnl < (worst.pnl ?? 0))) worst = trade;
  return worst ?? trades[0] ?? null;
}

/** 기간이 다른 두 곡선을 "며칠째 몇 시"로 겹친다(FE-BT-18). */
export function elapsedPoints(rows: [t: number, value: number][], cash: number): [t: number, value: number][] {
  const days = new Map<string, number>();
  return rows.map(([t, value]) => {
    const day = dayOf(t - 1);
    if (!days.has(day)) days.set(day, days.size);
    // 밤 시간을 빼고 08:00~20:00의 열두 시간만 이어 붙인다.
    const inside = Math.min(43_200, Math.max(0, t - dayStart(day) - 28_800));
    return [days.get(day)! * 43_200 + inside, ((value - cash) / cash) * 100];
  });
}
export const elapsedLabel = (t: number): string => `${Math.floor(Math.max(0, t - 1) / 43_200) + 1}일째`;

/** 시간축에 적을 날짜. 날이 바뀐 첫 점마다 하나씩이다. `real`이 아니면 `elapsedPoints`의 "며칠째"다. */
export function dayMarks(points: [t: number, value: number][], real: boolean): { t: number; text: string }[] {
  const marks: { t: number; text: string }[] = [];
  for (const [t] of points) {
    const text = real ? shortDay(dayOf(t - 1)) : elapsedLabel(t);
    if (marks.at(-1)?.text !== text) marks.push({ t, text });
  }
  return marks;
}

/** 자산 곡선의 점은 수십만 개가 될 수 있다. 작은 그림에는 고르게 뽑아 그린다. */
export function thin<Row>(rows: Row[], limit = 600): Row[] {
  if (rows.length <= limit) return rows;
  return Array.from({ length: limit }, (_, index) => rows[Math.round((index / (limit - 1)) * (rows.length - 1))]);
}

import { epochOf } from './market';
import type { TeamFill, TeamResult, TeamUnfilled } from './strategyResult';
import type { BacktestResult, BacktestSummary, Epoch, Order, StockRef, StrategySymbol, Trade } from './types';

/**
 * 며칠을 돌린 결과(#72, #89)를 백테스트 화면의 모양으로 바꾼다.
 * 서버는 체결과 시간별 평가 금액을 주고, 거래 묶기와 이긴 비율 같은 지표는 화면이 계산한다.
 */

export const WHY_UNFILLED: Record<TeamUnfilled['reason'], string> = {
  no_price: '다음 봉에 시가가 없어서 체결되지 않았어요',
  end_of_data: '다음 봉이 없어서 체결되지 않았어요',
  halted: '거래정지라서 체결되지 않았어요',
  no_cash: '돈이 모자라서 사지 못했어요',
};

export interface Given {
  /** 처음에 가진 돈 */
  cash: number;
  /** 봉 하나의 길이(분) */
  interval: number;
  /** 종목의 이름. 사고파는 종목이 먼저다 */
  stocks: readonly StockRef[];
  /** 기준 종목. 없으면 null */
  leader: StockRef | null;
  /** 끝까지 팔지 않은 종목의 마지막 종가. 모르면 없다 */
  lastClose: ReadonlyMap<string, number>;
  elapsedMs: number;
}

/** 체결은 그 봉의 시가에 되므로, 체결 시각은 그 봉이 시작한 시각이다 */
const startOf = (closed: string, interval: number): Epoch => epochOf(closed) - interval * 60;

/** 체결된 주문과 체결되지 않은 주문을 주문을 낸 순서로 */
export function ordersOf(result: Pick<TeamResult, 'fills' | 'unfilled'>, interval: number, nameOf: (code: string) => string): Order[] {
  const one = (o: TeamFill | TeamUnfilled): Omit<Order, 'id'> => {
    const fill = 'price' in o ? o : null;
    const symbol = o.code ?? '';
    const paid = fill && fill.side === 'sell' && fill.profit !== null ? fill.price * fill.shares - fill.profit : null;
    return {
      run_id: null, t: epochOf(o.ordered_at), symbol, name: nameOf(symbol), side: o.side, origin: fill?.reason ?? 'strategy',
      limit_price: null, quantity: o.shares, filled: fill ? o.shares : 0, avg_price: fill?.price ?? null, signal_price: null,
      status: fill ? 'filled' : (o as TeamUnfilled).reason === 'no_cash' ? 'rejected' : 'cancelled',
      note: fill ? '' : WHY_UNFILLED[(o as TeamUnfilled).reason] ?? '체결되지 않았어요', line: null,
      fills: fill ? [{ t: startOf(fill.bar_close_time, interval), price: fill.price, quantity: fill.shares, basis: 'trade' }] : [],
      fee: fill?.fee ?? 0, tax: fill?.tax ?? 0, pnl: fill?.profit ?? null,
      pnl_pct: fill?.profit != null && paid ? (fill.profit / paid) * 100 : null, trigger: null,
    };
  };
  return [...result.fills, ...result.unfilled].map(one).sort((a, b) => a.t - b.t).map((o, i) => ({ id: i + 1, ...o }));
}

/**
 * 체결을 거래로 묶는다. 판 것 하나가 거래 하나다. 산 가격은 그때까지 산 주식의 평균이고, 산 때는 그 주식을 처음 산 때다.
 * 손익은 서버가 준 값(수수료와 세금을 뺀 것)을 그대로 쓴다. 끝까지 팔지 않은 주식은 종목마다 "보유 중"인 거래 하나가 된다.
 */
export function tradesOf(fills: readonly TeamFill[], interval: number, nameOf: (code: string) => string, lastClose: ReadonlyMap<string, number>): Trade[] {
  const held = new Map<string, { shares: number; paid: number; fees: number; since: Epoch }>();
  const out: Omit<Trade, 'no'>[] = [];
  const blank = { signal_price: 0, market_buy_pct: null, market_sell_pct: null };
  for (const f of [...fills].sort((a, b) => epochOf(a.bar_close_time) - epochOf(b.bar_close_time))) {
    const symbol = f.code ?? '';
    const t = startOf(f.bar_close_time, interval);
    const now = held.get(symbol) ?? { shares: 0, paid: 0, fees: 0, since: t };
    const fee = f.fee ?? 0;
    if (f.side === 'buy') {
      held.set(symbol, { shares: now.shares + f.shares, paid: now.paid + f.price * f.shares, fees: now.fees + fee, since: now.shares ? now.since : t });
      continue;
    }
    if (now.shares <= 0) continue;
    const part = Math.min(1, f.shares / now.shares);
    const buy_price = Math.round(now.paid / now.shares);
    const boughtFee = now.fees * part;
    const cost = fee + (f.tax ?? 0) + boughtFee;
    const pnl = f.profit ?? (f.price - buy_price) * f.shares - cost;
    out.push({
      ...blank, symbol, name: nameOf(symbol), quantity: f.shares, buy_t: now.since, buy_price, sell_t: t, sell_price: f.price,
      exit: f.reason === 'stop_loss' ? 'stop_loss' : 'sell', pnl, pnl_pct: (pnl / (buy_price * f.shares)) * 100, cost,
    });
    held.set(symbol, { shares: now.shares - f.shares, paid: now.paid * (1 - part), fees: now.fees - boughtFee, since: now.since });
  }
  for (const [symbol, now] of held) {
    if (now.shares <= 0) continue;
    const buy_price = Math.round(now.paid / now.shares);
    const close = lastClose.get(symbol);
    // 마지막 종가를 모르면 손익을 0 으로 둔다. 팔 때 낼 수수료와 세금은 서버의 평가 금액처럼 빼지 않는다
    const pnl = close === undefined ? 0 : (close - buy_price) * now.shares - now.fees;
    out.push({
      ...blank, symbol, name: nameOf(symbol), quantity: now.shares, buy_t: now.since, buy_price, sell_t: null, sell_price: null,
      exit: 'open', pnl, pnl_pct: (pnl / now.paid) * 100, cost: now.fees,
    });
  }
  return out.sort((a, b) => a.buy_t - b.buy_t || (a.sell_t ?? Infinity) - (b.sell_t ?? Infinity)).map((t, i) => ({ no: i + 1, ...t }));
}

const mean = (values: number[]) => (values.length ? values.reduce((a, b) => a + b, 0) / values.length : null);
const sum = (values: number[]) => values.reduce((a, b) => a + b, 0);

export function summaryOf(
  equity: readonly [Epoch, number][], trades: readonly Trade[], result: Pick<TeamResult, 'fills' | 'unfilled'>, cash: number,
): BacktestSummary {
  const last = equity.at(-1)?.[1] ?? cash;
  let peak = cash;
  let mdd_pct = 0;
  let mdd_t: Epoch | null = null;
  for (const [t, value] of equity) {
    peak = Math.max(peak, value);
    const down = (value / peak - 1) * 100;
    if (down < mdd_pct) [mdd_pct, mdd_t] = [down, t];
  }
  const closed = trades.filter((t) => t.exit !== 'open');
  const won = closed.filter((t) => t.pnl > 0);
  const lost = closed.filter((t) => t.pnl < 0);
  const lostSum = -sum(lost.map((t) => t.pnl));
  return {
    return_pct: (last / cash - 1) * 100, pnl: last - cash, trades: closed.length, wins: won.length,
    win_rate_pct: closed.length ? (won.length / closed.length) * 100 : null, mdd_pct, mdd_t,
    avg_win_pct: mean(won.map((t) => t.pnl_pct)), avg_loss_pct: mean(lost.map((t) => t.pnl_pct)),
    profit_factor: lostSum > 0 ? sum(won.map((t) => t.pnl)) / lostSum : null,
    fees: sum(result.fills.map((f) => f.fee ?? 0)), taxes: sum(result.fills.map((f) => f.tax ?? 0)),
    slippage_pct: null, days: new Set(equity.map(([t]) => Math.floor((t + 9 * 3_600) / 86_400))).size,
    blocked: result.unfilled.filter((u) => u.reason === 'no_cash').length,
  };
}

/** 자산 곡선에 점을 찍는 간격(초) */
export const EVERY = 300;

/** 5분마다 하나씩만 남긴다. 그 5분 안의 마지막 기록이 그 칸의 값이다. 서버는 봉마다 적어서 1분봉 전략이면 1분마다 온다 */
export function everyFive(equity: BacktestResult['equity']): BacktestResult['equity'] {
  const last = new Map<number, BacktestResult['equity'][number]>();
  for (const row of equity) last.set(Math.ceil(row[0] / EVERY), row);
  return [...last.values()];
}

/**
 * 서버의 답을 결과 화면이 쓰는 모양으로. 요약 숫자(최대 낙폭 등)는 봉마다의 자산 곡선으로 세고,
 * 곡선 자체는 화면이 그리는 5분 간격으로 줄여 담는다. 결과를 브라우저에 저장하는데 곡선이 그 크기의 거의 전부이기 때문이다.
 */
export function backtestResultOf(result: TeamResult, given: Given): BacktestResult {
  const { cash, interval, stocks, leader } = given;
  const names = new Map([...stocks, ...(leader ? [leader] : [])].map((s) => [s.symbol, s.name]));
  const nameOf = (code: string) => names.get(code) ?? code;
  const equity = (result.equity ?? []).map(({ bar_close_time, value }): [Epoch, number] => [startOf(bar_close_time, interval), value]);
  const trades = tradesOf(result.fills, interval, nameOf, given.lastClose);
  const role = (s: StockRef, as: StrategySymbol['role']): StrategySymbol => ({ ...s, role: as });
  const traded = new Set(stocks.map((s) => s.symbol));
  const summary = summaryOf(equity, trades, result, cash);
  const count = (n: number) => n.toLocaleString('ko-KR');
  const sides = (side: 'buy' | 'sell') => result.fills.filter((f) => f.side === side).length;
  const stops = result.fills.filter((f) => f.reason === 'stop_loss').length;
  const open = trades.filter((t) => t.exit === 'open').length;
  const facts = [
    `수수료 ${count(summary.fees)}원과 세금 ${count(summary.taxes)}원을 냈어요.`,
    stops > 0 && `손절로 ${count(stops)}번 팔았어요.`,
    summary.blocked > 0 && `돈이 모자라서 사지 못한 주문이 ${count(summary.blocked)}건 있어요.`,
    open > 0 && `${count(open)}종목은 끝까지 팔지 않았어요. 마지막 종가로 셈했어요.`,
  ].filter((text): text is string => Boolean(text));
  return {
    summary, line: `거래일 ${summary.days}일 동안 ${count(sides('buy'))}번 사고 ${count(sides('sell'))}번 팔았어요.`, facts, equity: everyFive(equity), index: [], trades,
    orders: ordersOf(result, interval, nameOf),
    symbols: [...stocks.map((s) => role(s, 'trade')), ...(leader && !traded.has(leader.symbol) ? [role(leader, 'watch')] : [])],
    watches: [], watch_hits: { bars: equity.length, on: {} }, digest: '',
    notes: ['주문은 다음 봉의 시가에 체결돼요.', '같은 1분에는 고른 종목의 순서대로 사고팔아요.'], elapsed_ms: given.elapsedMs,
  };
}

import { ordersOf } from '../../api/backtestResult';
import { ApiError } from '../../api/client';
import { epochOf, isoKst } from '../../api/market';
import type { TeamRunRequest } from '../../api/strategyRequests';
import type { TeamCondition, TeamFill, TeamResult, TeamTraceRow, TeamUnfilled, TeamUnit } from '../../api/strategyResult';
import type { Backtest, DebugFrame, DebugSession, Epoch, Order, RunEvent, Trade, WatchSpec } from '../../api/types';
import { kst, kstEpoch, num, pct, won } from '../../format';

/**
 * 디버거가 넘겨 보는 장면을 만든다. 서버에는 디버거의 주소가 없어서, 저장해 둔 백테스트를 같은 값으로 다시 돌리면서
 * 거래 하나의 앞뒤만 봉마다의 조건 값(trace, #117)을 받아 화면의 모양으로 바꾼다.
 * 서버가 주지 않는 시장 등락률과 함께 있던 일은 지어내지 않고 비워 둔다.
 */

/** 사기로 한 봉보다 이만큼 앞의 봉부터, 판 봉보다 이만큼 뒤의 봉까지 본다 */
export const BEFORE = 30;
export const AFTER = 10;

/** 장면을 만들지 못한 까닭 */
export const WHY = {
  notDone: '아직 끝나지 않은 백테스트예요.',
  noTrade: '이 백테스트에 없는 거래예요.',
  noBuy: '이 거래를 산 주문을 찾지 못했어요. 백테스트를 다시 돌려 주세요.',
  oldServer: '시세 서버가 아직 봉마다의 조건 값을 주지 않아요. 서버가 바뀐 뒤에 다시 열어 주세요.',
  noBars: '이 거래의 앞뒤 봉을 받지 못했어요.',
  changed: '다시 돌린 결과가 저장된 결과와 달라요. 백테스트를 다시 돌려 주세요.',
};

/** 이 거래를 산 주문. 거래의 산 때는 그 주식을 처음 산 체결의 시각이다 */
const boughtBy = (orders: readonly Order[], trade: Trade) =>
  orders.find((o) => o.symbol === trade.symbol && o.side === 'buy' && o.fills.some((f) => f.t === trade.buy_t));
const soldBy = (orders: readonly Order[], trade: Trade) =>
  orders.find((o) => o.symbol === trade.symbol && o.side === 'sell' && o.fills.some((f) => f.t === trade.sell_t));

export interface Asked {
  trade: Trade;
  /** 그 거래를 산 날 */
  day: string;
  request: TeamRunRequest;
}

/**
 * 저장된 백테스트의 no 번 거래를 다시 돌릴 요청. 사기로 한 봉의 BEFORE 봉 앞부터 판 봉의 AFTER 봉 뒤까지를 묻고, 산 날을 넘지 않는다.
 * 그날 팔지 않았으면 그날의 끝까지다. interval 은 전략이 보는 봉의 길이(분)다.
 */
export function askFor(backtest: Backtest, no: number, interval: number): Asked {
  const { result, request, source } = backtest;
  if (!result) throw new ApiError(WHY.notDone, 404);
  const trade = result.trades.find((t) => t.no === no);
  if (!trade) throw new ApiError(WHY.noTrade, 404);
  const buy = boughtBy(result.orders, trade);
  if (!buy) throw new ApiError(WHY.noBuy, 404);
  const day = kst(trade.buy_t).day;
  const [first, last] = [kstEpoch(day), kstEpoch(day) + 86_400 - 1];
  const bar = interval * 60;
  const soldToday = trade.sell_t !== null && kst(trade.sell_t).day === day;
  const to = soldToday ? Math.min(last, trade.sell_t! + bar * (AFTER + 1)) : last;
  const { symbols = [], leader = null, from, to: until, cash, fee_pct, tax_pct } = request;
  return {
    trade, day,
    request: {
      source, codes: symbols, leader, from, to: until, cash, fee_pct, tax_pct,
      trace: { code: trade.symbol, from: isoKst(Math.max(first, buy.t - bar * BEFORE)), to: isoKst(to) },
    },
  };
}

const UNIT: Record<TeamUnit, (v: number) => string> = {
  원: (v) => won(v),
  '%': (v) => `${Number(v.toFixed(2))}%`,
  주: (v) => `${num(v)}주`,
  '': (v) => String(Number(v.toFixed(2))),
};

/** 조건의 두 값을 글로. 서버가 값을 구하지 못했으면 "값 없음"이다 */
export function valueOf({ left, right, unit }: Pick<TeamCondition, 'left' | 'right' | 'unit'>): string {
  const write = UNIT[unit] ?? UNIT[''];
  if (left === null && right === null) return '값 없음';
  return [left !== null && `왼쪽 ${write(left)}`, right !== null && `오른쪽 ${write(right)}`].filter(Boolean).join(', ');
}

const tight = (text: string) => text.replace(/\s+/g, '');

/** 받은 봉들에 나온 조건을 처음 나온 순서로. 줄은 코드에서 그 글이 처음 나오는 줄이고, 찾지 못하면 첫 줄이다 */
export function watchesOf(rows: readonly TeamTraceRow[], source: string): WatchSpec[] {
  const lines = source.split('\n').map(tight);
  const texts = [...new Set(rows.flatMap((r) => r.conditions.map((c) => c.text)))];
  return texts.map((text) => {
    const at = lines.findIndex((line) => line.includes(tight(text)));
    return { id: text, text, symbol: null, per_member: false, line: at < 0 ? 1 : at + 1 };
  });
}

const frameOf = ({ bar_close_time, conditions, position }: TeamTraceRow): DebugFrame => {
  const t = epochOf(bar_close_time);
  const held = position.shares > 0 && position.avg_entry_price !== null && position.return_pct !== null;
  return {
    t, at: t, events: [], market_pct: { KOSPI: null, KOSDAQ: null },
    lights: conditions.map((c) => ({ id: c.text, state: c.passed, value: valueOf(c), members: [] })),
    position: held ? { quantity: position.shares, avg_price: position.avg_entry_price!, return_pct: position.return_pct! } : null,
  };
};

type Raw = TeamFill | TeamUnfilled;
const isFill = (o: Raw): o is TeamFill => 'price' in o;

/** 주문을 낸 봉과 결과가 나온 봉에 적을 말. 체결은 그 봉의 시가에 된다 */
function eventsOf(order: Order, raw: Raw): Omit<RunEvent, 'seq'>[] {
  const { id, symbol, side, quantity } = order;
  const why = isFill(raw) && raw.reason === 'stop_loss' ? '손절 기준에 닿아' : '조건이 맞아';
  const made: Omit<RunEvent, 'seq'> = {
    t: order.t, kind: 'decision', symbol, order_id: id, level: 'info',
    text: `${why} ${num(quantity)}주를 ${side === 'buy' ? '사기로' : '팔기로'} 했어요.`,
  };
  const closed = epochOf(raw.bar_close_time);
  const ended: Omit<RunEvent, 'seq'> = isFill(raw)
    ? { t: closed, kind: 'fill', symbol, order_id: id, level: 'good', text: `${num(quantity)}주를 이 봉의 시가 ${won(raw.price)}에 ${side === 'buy' ? '샀어요' : '팔았어요'}.` }
    : { t: closed, kind: raw.reason === 'no_cash' ? 'reject' : 'cancel', symbol, order_id: id, level: 'warn', text: `${order.note}.` };
  return [made, ended];
}

/**
 * 다시 돌린 답을 디버거의 장면으로. 봉 하나가 한 장이고, 조건과 보유는 서버가 준 그대로다.
 * 주문은 이 거래를 사기로 한 때부터 판 주문까지의 것이고, 같은 종목의 다른 주문은 그 봉의 한 일에만 나온다.
 */
export function sessionOf(backtest: Backtest, { trade, day }: Asked, result: TeamResult, interval: number): DebugSession {
  if (!result.ok) throw new ApiError(result.errors.map((e) => e.message).join(' ') || '돌리지 못했어요.', 0);
  if (!Array.isArray(result.trace)) throw new ApiError(WHY.oldServer, 0);
  const frames = result.trace.map(frameOf).sort((a, b) => a.t - b.t);
  if (frames.length === 0) throw new ApiError(WHY.noBars, 0);

  // ordersOf 와 같은 순서로 늘어놓아, 주문마다 서버가 준 원래 항목을 짝짓는다
  const raws = [...result.fills, ...result.unfilled].sort((a, b) => epochOf(a.ordered_at) - epochOf(b.ordered_at));
  const all = ordersOf(result, interval, () => trade.name)
    .map((o, i) => ({ order: { ...o, signal_price: raws[i]!.signal_price ?? null }, raw: raws[i]! }))
    .filter(({ order }) => order.symbol === trade.symbol);
  const orders = all.map((x) => x.order);
  const buy = boughtBy(orders, trade);
  const start = buy ? frames.findLastIndex((f) => f.t <= buy.t) : -1;
  if (!buy || start < 0) throw new ApiError(WHY.changed, 0);
  const sell = soldBy(orders, trade);

  const byClose = new Map(frames.map((f, i) => [f.t, i]));
  let seq = 0;
  for (const { order, raw } of all) {
    for (const e of eventsOf(order, raw)) {
      const at = byClose.get(e.t);
      // 체결 시각은 그 봉이 시작한 때로 적는다. 거래의 산 때, 판 때와 같은 시각이다
      if (at !== undefined) frames[at]!.events.push({ ...e, seq: (seq += 1), t: e.kind === 'fill' ? order.fills[0]!.t : e.t });
    }
  }

  const frameAt = (o: Order | undefined) => {
    const raw = all.find((x) => x.order === o)?.raw;
    return raw && byClose.get(epochOf(raw.bar_close_time));
  };
  const lit = frames[start]!.lights;
  const moments: DebugSession['moments'] = [{
    kind: 'before', frame: start, t: frames[start]!.t, title: '매수 직전',
    detail: lit.length ? `조건 ${lit.length}개 가운데 ${lit.filter((l) => l.state).length}개가 켜졌어요` : '사기로 했어요',
  }];
  const bought = frameAt(buy);
  if (bought !== undefined) {
    moments.push({ kind: 'buy', frame: bought, t: frames[bought]!.t, title: '매수', detail: `${num(buy.filled)}주를 ${won(buy.avg_price)}에 샀어요` });
  }
  const sold = frameAt(sell);
  const end = frames.length - 1;
  if (sold !== undefined) {
    moments.push({
      kind: 'sell', frame: sold, t: frames[sold]!.t, title: trade.exit === 'stop_loss' ? '손절' : '매도',
      detail: `${won(trade.sell_price)}에 팔았어요 (${pct(trade.pnl_pct)})`,
    });
  } else if (!sell || kst(trade.sell_t!).day !== day) {
    const held = frames[end]!.position;
    moments.push({ kind: 'sell', frame: end, t: frames[end]!.t, title: '그날의 마지막', detail: held ? `${num(held.quantity)}주를 팔지 않고 갖고 있었어요` : '' });
  }

  const until: Epoch = Math.min(sell?.t ?? Infinity, frames[end]!.t);
  return {
    backtest_id: backtest.id, day, interval, source: backtest.source,
    trade: { ...trade, signal_price: buy.signal_price ?? 0 },
    orders: orders.filter((o) => o.t >= buy.t && o.t <= until),
    watches: watchesOf(result.trace, backtest.source), symbols: backtest.result!.symbols,
    frames, start, moments, findings: [],
  };
}

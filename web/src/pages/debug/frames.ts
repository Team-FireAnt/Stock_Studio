import type { DebugFrame, DebugSession, Epoch, Fill, Market, Order, RunEvent, Trade } from '../../api/types';
import { pct, won } from '../../format';
import { averagePrice } from '../../parts/trades';

/** 디버거의 계산. 화면에는 멈춘 장까지 알 수 있었던 것만 나오므로, 뒤의 일을 덜어 내는 일도 여기서 한다 */

/** t 에 만들어지고 있던 봉이 닫힌 장. 마지막 봉보다 뒤면 마지막 장 */
export function frameAt(frames: readonly DebugFrame[], t: Epoch): number {
  const at = frames.findIndex((f) => f.t > t);
  return at < 0 ? frames.length - 1 : at;
}

/** 이 장에서 이 주문에 무슨 일이 있었는지 */
const tells = ({ events }: DebugFrame, { id }: Order) => events.some((e) => e.order_id === id);

/** 이 장에서 무슨 일이 있던 주문들 */
export const ordersAt = (orders: readonly Order[], frame: DebugFrame) => orders.filter((o) => tells(frame, o));

/** n 다음에 이 주문들에 무슨 일이 있는 장. 더 없으면 null */
export function nextOrder(frames: readonly DebugFrame[], orders: readonly Order[], n: number): number | null {
  const at = frames.findIndex((f, i) => i > n && orders.some((o) => tells(f, o)));
  return at < 0 ? null : at;
}

export interface Done extends RunEvent {
  /** 이 거래보다 앞이나 뒤의 일이면 그렇다고 적는다. 같은 종목을 하루에 여러 번 사고팔 수 있다 */
  when: string;
}

/** 이 장에서 거래하는 종목에 한 일 */
export function doneAt(frame: DebugFrame, { trade, orders }: Pick<DebugSession, 'trade' | 'orders'>): Done[] {
  const first = Math.min(...orders.map((o) => o.t));
  const when = (t: Epoch) => (t < first ? '이 거래 전' : trade.sell_t !== null && t > trade.sell_t ? '이 거래 뒤' : '');
  return frame.events
    .filter((e) => e.symbol === trade.symbol || e.symbol === null)
    .map((e) => ({ ...e, when: e.symbol === null ? '' : when(e.t) }));
}

/**
 * n번째 장까지 알 수 있었던 주문. 주문에는 끝난 뒤의 결과까지 적혀 있으므로, 아직 내지 않은 주문은 빼고
 * 결과가 나오지 않은 주문은 기다리는 중으로 되돌린다.
 */
export function ordersBy(orders: readonly Order[], frames: readonly DebugFrame[], n: number): Order[] {
  return orders.flatMap((o): Order[] => {
    const made = frames.findIndex((f) => tells(f, o));
    if (made < 0 || made > n) return [];
    if (frames.findLastIndex((f) => tells(f, o)) <= n) return [o];
    const unknown = { filled: 0, avg_price: null, fills: [], fee: 0, tax: 0, pnl: null, pnl_pct: null, note: '' };
    return [{ ...o, status: 'open', ...unknown }];
  });
}

/** 시장 등락률의 선. 차트는 점을 봉이 시작한 시각에 맞춘다. interval 은 전략이 보는 봉의 길이(분) */
export const marketLine = (frames: readonly DebugFrame[], market: Market, interval: number): [Epoch, number][] =>
  frames.flatMap(({ t, market_pct }): [Epoch, number][] => {
    const value = market_pct[market];
    return value === null ? [] : [[t - interval * 60, value]];
  });

const HOW: Record<Fill['basis'], string> = {
  book: '주문이 닿은 순간 팔겠다고 나와 있던 가격 가운데 싼 것부터 샀어요.',
  trade: '그 순간의 호가가 없어서, 직전 가격보다 한 호가 비싸게 산 것으로 셈했어요.',
  limit: '바로 사지 못한 수량은 한도 가격에 걸어 두었고, 그보다 싸게 거래된 때에 그 가격으로 산 것으로 셈했어요.',
};

/** 신호가 난 가격과 실제로 산 가격의 차이, 그리고 산 가격을 어떻게 셈했는지 */
export function boughtWords(trade: Pick<Trade, 'signal_price' | 'buy_price'>, fills: Pick<Fill, 'basis'>[]): string {
  const { signal_price: signal, buy_price: paid } = trade;
  const gap = paid - signal;
  const how = [...new Set(fills.map((f) => HOW[f.basis]))].join(' ');
  if (gap === 0) return `신호가 난 가격 그대로 ${won(paid)}에 샀어요. ${how}`;
  const far = `${averagePrice(Math.abs(gap))}(${size((gap / signal) * 100)}) ${gap > 0 ? '비싸게' : '싸게'}`;
  return `신호가 난 가격은 ${won(signal)}, 산 가격은 ${averagePrice(paid)}이라 한 주에 ${far} 샀어요. ${how}`;
}

/** 판 가격과 산 가격의 차이에서 손익까지. signal 은 팔기로 한 순간의 가격이다 */
export function soldWords({ buy_price, sell_price, cost, pnl, pnl_pct }: Trade, signal: number | null): string {
  if (sell_price === null) return '';
  const change = (sell_price / buy_price - 1) * 100;
  const where = change === 0 ? '산 가격과 같은' : `산 가격보다 ${size(change)} ${change > 0 ? '높은' : '낮은'}`;
  return `${where} ${averagePrice(sell_price)}에 팔았어요. ${signal === null ? '' : `${missedBy(signal, sell_price)} `}`
    + `수수료와 세금 ${won(cost)}을 빼면 ${pnl < 0 ? '손실' : '이익'}은 ${won(Math.abs(pnl))}(${pct(pnl_pct)})이에요.`;
}

/** 팔기로 한 순간의 가격과 실제로 판 가격의 차이 */
function missedBy(signal: number, got: number): string {
  if (got === signal) return '팔기로 한 순간의 가격 그대로예요.';
  const far = `${averagePrice(Math.abs(got - signal))}(${size((got / signal - 1) * 100)})`;
  return `팔기로 한 순간의 가격은 ${averagePrice(signal)}이라 한 주에 ${far} ${got < signal ? '싸게' : '비싸게'} 팔렸어요.`;
}

/** 부호를 뗀 퍼센트. 방향은 "높은", "싸게" 같은 말로 적는다 */
const size = (v: number) => `${Math.abs(v).toFixed(2)}%`;

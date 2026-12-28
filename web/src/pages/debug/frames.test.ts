import { describe, expect, it } from 'vitest';
import type { DebugFrame, Order, RunEvent, Trade } from '../../api/types';
import { kstEpoch } from '../../format';
import { boughtWords, doneAt, frameAt, marketLine, nextOrder, ordersBy, soldWords } from './frames';

const DAY = '2026-11-30';
const at = (time: string) => kstEpoch(DAY, time);
const event = (time: string, kind: RunEvent['kind'], order_id: number | null, symbol: string | null = 'A'): RunEvent =>
  ({ seq: 0, t: at(time) + 2, kind, symbol, order_id, text: '', level: 'info' });
const frame = (time: string, events: RunEvent[] = [], kospi: number | null = 0.1): DebugFrame =>
  ({ t: at(time), at: at(time) + 2, lights: [], position: null, market_pct: { KOSPI: kospi, KOSDAQ: null }, events });

// 09:02 봉을 보고 사서 다음 봉에서 체결되고, 09:04 봉이 만들어지는 동안 팔았다. 09:03 에는 다른 종목이 움직였다
const frames = [
  frame('09:01', [], null),
  frame('09:02', [event('09:02', 'decision', null), event('09:02', 'order', 1)]),
  frame('09:03', [event('09:02', 'fill', 1), event('09:03', 'order', 9, 'B')]),
  frame('09:04', [event('09:03', 'decision', null), event('09:03', 'order', 2), event('09:03', 'fill', 2)]),
  frame('09:05'),
];
const order = (id: number, side: Order['side']): Order => ({
  id, run_id: null, t: at('09:02') + 2, symbol: 'A', name: '가', side, origin: side === 'buy' ? 'strategy' : 'stop_loss',
  limit_price: 1_010, quantity: 3, filled: 3, avg_price: 1_000, signal_price: 1_000,
  status: 'filled', note: '까닭', line: 7,
  fills: [{ t: at('09:02') + 2, price: 1_000, quantity: 3, basis: 'book' }], fee: 5, tax: 6, pnl: null, pnl_pct: null, trigger: null,
});
const orders = [order(1, 'buy'), order(2, 'sell')];

describe('장 찾기', () => {
  it('누른 봉이 닫힌 장으로 간다', () => {
    expect(frameAt(frames, at('09:00'))).toBe(0); // 09:00 에 시작한 봉은 09:01 에 닫힌다
    expect(frameAt(frames, at('09:03'))).toBe(3);
    expect(frameAt(frames, at('10:00'))).toBe(4);
  });
  it('다음 주문은 이 거래의 것만 찾는다', () => {
    expect([0, 1, 2, 3].map((n) => nextOrder(frames, orders, n))).toEqual([1, 2, 3, null]);
    expect(nextOrder(frames, orders.slice(0, 1), 2)).toBeNull();
  });
  it('이 장에서 한 일은 이 종목의 것만, 이 거래의 앞이나 뒤면 그렇게 적는다', () => {
    const mine = { trade: { symbol: 'A', sell_t: at('09:03') + 2 } as Trade, orders };
    expect(doneAt(frames[2]!, mine).map((e) => [e.kind, e.when])).toEqual([['fill', '']]);
    const busy = frame('09:05', [event('09:01', 'fill', 7), event('09:02', 'fill', 1), event('09:04', 'order', 8)]);
    expect(doneAt(busy, mine).map((e) => e.when)).toEqual(['이 거래 전', '', '이 거래 뒤']);
    expect(doneAt(busy, { ...mine, trade: { ...mine.trade, sell_t: null } }).at(-1)!.when).toBe('');
  });
});

describe('그때까지 알 수 있었던 주문', () => {
  it('내기 전에는 없고, 결과가 나오기 전에는 기다리는 중이다', () => {
    expect(ordersBy(orders, frames, 0)).toEqual([]);
    const [waiting] = ordersBy(orders, frames, 1);
    expect(waiting).toMatchObject({ id: 1, status: 'open', filled: 0, avg_price: null, fills: [], fee: 0, note: '' });
  });
  it('체결된 뒤에는 그대로 보이고, 뒤의 매도는 아직 없다', () => {
    expect(ordersBy(orders, frames, 2)).toEqual([orders[0]]);
    expect(ordersBy(orders, frames, 3)).toEqual(orders);
  });
});

it('시장의 선은 값을 아는 봉의 시작 시각에 놓는다', () => {
  expect(marketLine(frames, 'KOSPI', 1).slice(0, 2)).toEqual([[at('09:01'), 0.1], [at('09:02'), 0.1]]);
  expect(marketLine([frame('09:30')], 'KOSPI', 30)).toEqual([[at('09:00'), 0.1]]);
  expect(marketLine(frames, 'KOSDAQ', 1)).toEqual([]);
});

describe('가격의 차이를 말로', () => {
  // 173,100원에 신호가 나고 173,200원에 샀다: 100 / 173,100 = 0.0578%
  it('얼마나 비싸게 샀는지', () => {
    expect(boughtWords({ signal_price: 173_100, buy_price: 173_200 }, [{ basis: 'book' }])).toContain('한 주에 100원(0.06%) 비싸게 샀어요');
    expect(boughtWords({ signal_price: 1_000, buy_price: 990 }, [{ basis: 'book' }])).toContain('한 주에 10원(1.00%) 싸게 샀어요');
    expect(boughtWords({ signal_price: 1_000, buy_price: 1_000 }, [{ basis: 'trade' }])).toMatch(/그대로 1,000원에 샀어요.*한 호가 비싸게/);
  });
  it('값을 셈한 방법은 실제로 쓴 것만, 한 번씩', () => {
    const said = boughtWords({ signal_price: 1_000, buy_price: 1_000 }, [{ basis: 'book' }, { basis: 'limit' }, { basis: 'limit' }]);
    expect(said).toMatch(/나와 있던 가격 가운데 싼 것부터 샀어요\. 바로 사지 못한 수량은 한도 가격에/);
    expect(said.match(/바로 사지 못한/g)).toHaveLength(1);
    expect(said).not.toContain('호가가 없어서');
  });
  // 170,800 / 173,200 = −1.3857%. 비용 3,931원을 빼면 −27,931원이다
  it('판 가격, 팔기로 한 순간의 가격과의 차이, 비용을 뺀 손익', () => {
    const trade = { buy_price: 173_200, sell_price: 170_800, cost: 3_931, pnl: -27_931, pnl_pct: -1.6124 } as Trade;
    const [before, after] = ['산 가격보다 1.39% 낮은 170,800원에 팔았어요.', '수수료와 세금 3,931원을 빼면 손실은 27,931원(−1.61%)이에요.'];
    // 100 / 170,900 = 0.0585%
    expect(soldWords(trade, 170_900)).toBe(`${before} 팔기로 한 순간의 가격은 170,900원이라 한 주에 100원(0.06%) 싸게 팔렸어요. ${after}`);
    expect(soldWords(trade, 170_700)).toContain('한 주에 100원(0.06%) 비싸게 팔렸어요');
    expect(soldWords(trade, 170_800)).toBe(`${before} 팔기로 한 순간의 가격 그대로예요. ${after}`);
    expect(soldWords({ ...trade, sell_price: null }, null)).toBe('');
  });
});

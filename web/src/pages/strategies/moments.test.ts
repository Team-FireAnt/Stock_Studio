import { describe, expect, it } from 'vitest';
import type { Drawings, Order } from '../../api/types';
import { momentsOf, rangeAt, roomOf } from './moments';

const empty: Drawings = { interval: 1, plots: [], hlines: [], highlights: [], marks: [] };
const order = (o: Partial<Order>) =>
  ({ symbol: 'B', side: 'buy', filled: 10, t: 0, fills: [], line: 9, ...o }) as Order;
const drawings: Drawings = {
  ...empty,
  marks: [{ id: 'm', name: '돌파', color: 'red', symbol: 'A', line: 5, times: [300, 60] }],
  highlights: [{ id: 'h', name: 'surge', color: 'yellow', symbol: 'A', line: 6, ranges: [[120, 240]] }],
};

describe('넘겨 볼 순간', () => {
  it('체결된 주문만 체결된 시각의 순서로 준다', () => {
    const orders = [
      order({ side: 'sell', t: 500, line: 12, fills: [{ t: 502, price: 1, quantity: 10, basis: 'book' }] }),
      order({ t: 100, fills: [{ t: 103, price: 1, quantity: 10, basis: 'book' }] }),
      order({ t: 200, filled: 0, status: 'rejected' }),
    ];
    expect(momentsOf({ orders, drawings })).toEqual([
      { t: 103, symbol: 'B', name: '매수', line: 9 },
      { t: 502, symbol: 'B', name: '매도', line: 12 },
    ]);
  });

  it('매매가 없으면 표시와 칠한 구간의 시작을 준다', () => {
    expect(momentsOf({ orders: [order({ filled: 0 })], drawings }).map((m) => [m.t, m.name])).toEqual([
      [60, '돌파'], [120, 'surge'], [300, '돌파'],
    ]);
    expect(momentsOf({ orders: [], drawings: empty })).toEqual([]);
  });
});

describe('보여 줄 구간', () => {
  const now = 100_000;
  /** 순간의 앞과 뒤로 보이는 봉 수 */
  const around = (ago: number, room: number, tf: '1m' | '5m' = '1m') => {
    const sec = tf === '1m' ? 60 : 300;
    const r = rangeAt(now - ago * sec, tf, now, room);
    const after = (r.t - now) / sec + ago + r.extra;
    return { after, before: r.count - after, count: r.count, live: r.t === now };
  };

  it('들어가면 지금까지 이어서 보여 준다', () => {
    expect(around(100, 150)).toMatchObject({ live: true, before: 20 });
    expect(around(100, 150, '5m')).toMatchObject({ live: true, before: 20 });
    expect(around(1, 150).count).toBe(80); // 방금 있던 일도 앞의 흐름과 함께 본다
    expect(around(1, 60).count).toBe(60);
  });

  it('들어가지 않으면 그 앞뒤를 보여 준다', () => {
    for (const [ago, room] of [[600, 150], [50, 60]] as const) {
      const { live, before, after, count } = around(ago, room);
      expect(live).toBe(false);
      expect(count).toBe(room);
      expect(before).toBeGreaterThanOrEqual(20);
      expect(after).toBeGreaterThan(before);
    }
  });

  it('차트가 좁으면 봉을 덜 담는다', () => {
    expect(roomOf(396)).toBeLessThan(roomOf(792));
    expect([roomOf(100), roomOf(3_000)]).toEqual([50, 150]);
  });
});

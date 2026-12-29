import { describe, expect, it } from 'vitest';
import type { Drawings, Order, Run, RunEvent, RunPatch } from '../../api/types';
import { kstEpoch } from '../../format';
import { apply, catchUp, marketLine, missed, viewOf } from './merge';

const at = (hhmm: string, s = 0) => kstEpoch('2026-12-23', hhmm) + s;
const event = (seq: number): RunEvent => ({
  seq, t: at('09:35', seq), kind: 'fill', symbol: 'B', text: `${seq}`, level: 'info', order_id: null,
});
const order = (id: number, more: Partial<Order> = {}) =>
  ({ id, t: at('09:35', id), symbol: 'B', side: 'buy', status: 'open', filled: 0, quantity: 10, ...more }) as Order;
const drawings = (more: Partial<Drawings> = {}): Drawings => ({
  interval: 1, plots: [], hlines: [], highlights: [], marks: [], ...more,
});
const plot = (points: [number, number | null][]) =>
  ({ id: 'p', name: '최고가', color: 'purple', pane: 'price', unit: 'price', symbol: 'B', line: 3, points }) as const;
const band = (ranges: [number, number][]) => ({
  id: 'h', name: 'trigger', color: 'yellow', symbol: 'A', line: 2, ranges,
});

const run = (more: Partial<Run> = {}): Run => ({
  id: 1, strategy_id: 4, name: '전략', mode: 'paper', status: 'running', status_note: '',
  day: '2026-12-23', start: null,
  clock: at('09:35'), speed: 30, started: 0, source: '', symbols: [], watches: [], lights: [],
  met: null, orders: [], events: [], trades: [], drawings: drawings(), market_pct: { KOSPI: null, KOSDAQ: null }, market: [],
  account: {
    initial: 100, cash: 100, value: 0, equity: 100, pnl: 0, pnl_pct: 0,
    day_pnl: 0, day_pnl_pct: 0, day_buy: 0, positions: [],
  },
  ...more,
});
const patch = (clock: number, more: Partial<RunPatch> = {}): RunPatch => ({
  clock, status: 'running', status_note: '', speed: 30, ...more,
});

describe('조각 하나 합치기', () => {
  it('새것은 뒤에 붙이고, 같은 번호의 것은 제자리에서 바꾼다', () => {
    const before = viewOf(run({ events: [event(1)], orders: [order(1), order(2)] }));
    const after = apply(before, patch(at('09:36'), {
      events: [event(1), event(2)], orders: [order(1, { status: 'filled', filled: 10 }), order(3)],
      status: 'paused', speed: 300,
    })).run;
    expect(after.events.map((e) => e.seq)).toEqual([1, 2]);
    expect(after.orders.map((o) => [o.id, o.status])).toEqual([[1, 'filled'], [2, 'open'], [3, 'open']]);
    expect(after).toMatchObject({ clock: at('09:36'), status: 'paused', speed: 300 });
  });

  it('그림은 점, 구간, 표시마다 이어 붙인다', () => {
    const mark = (times: number[]) => ({ id: 'm', name: '신호', color: 'red', symbol: 'A', line: 4, times });
    const before = viewOf(run({
      drawings: drawings({
        plots: [plot([[1, 10], [2, 11]])], highlights: [band([[1, 1], [5, 6]])], marks: [mark([1])],
      }),
    }));
    const { drawings: after } = apply(before, patch(at('09:36'), {
      drawings: drawings({
        plots: [plot([[2, 12], [3, null]]), { ...plot([[3, 7]]), symbol: 'C' }],
        highlights: [band([[5, 7], [9, 9]])], marks: [mark([1, 3])],
      }),
    })).run;
    expect(after.plots.map((p) => p.symbol)).toEqual(['B', 'C']);
    expect(after.plots.map((p) => p.points)).toEqual([[[1, 10], [2, 12], [3, null]], [[3, 7]]]);
    expect(after.highlights[0]!.ranges).toEqual([[1, 1], [5, 7], [9, 9]]);
    expect(after.marks[0]!.times).toEqual([1, 3]);
  });

  it('조각에 없는 것은 같은 값 그대로라서 차트와 표가 다시 계산하지 않는다', () => {
    const before = viewOf(run({ events: [event(1)], orders: [order(1, { filled: 3 })] }));
    const after = apply(before, patch(at('09:35', 30)));
    for (const key of ['events', 'orders', 'trades', 'lights', 'drawings', 'account', 'market'] as const) {
      expect(after.run[key]).toBe(before.run[key]);
    }
  });

  it('조건이 모두 맞은 종목은 온 것으로 바꾸고, 오지 않았으면 그대로 둔다', () => {
    const before = viewOf(run({ met: { t: null, names: [] } }));
    const met = { t: at('09:36'), names: ['한미반도체'] };
    const after = apply(before, patch(at('09:36', 2), { met }));
    expect(after.run.met).toEqual(met);
    expect(apply(after, patch(at('09:36', 3))).run.met).toEqual(met);
    expect(apply(after, patch(at('09:36', 3), { met: null })).run.met).toBeNull();
  });

  it('같은 조각을 두 번 합쳐도 결과가 같다', () => {
    const p = patch(at('09:36', 3), {
      events: [event(1)], orders: [order(1, { filled: 1 })], market_pct: { KOSPI: 0.5, KOSDAQ: null },
      drawings: drawings({ plots: [plot([[1, 10]])], highlights: [band([[1, 2]])] }),
    });
    const once = apply(viewOf(run()), p);
    expect(apply(once, p)).toEqual(once);
  });

});

describe('전부 읽는 사이에 온 조각', () => {
  it('읽은 것보다 오래된 조각은 버린다', () => {
    const read = viewOf(run({ clock: at('09:36'), orders: [order(1, { status: 'filled' })] }));
    const after = catchUp(read, [
      patch(at('09:35', 50), { orders: [order(1)] }),
      patch(at('09:36'), { events: [event(1)] }),
      patch(at('09:36', 10), { orders: [order(2)] }),
    ]);
    expect(after.run.orders.map((o) => o.status)).toEqual(['filled', 'open']);
    expect(after.run.events).toHaveLength(1);
    expect(after.run.clock).toBe(at('09:36', 10));
  });

  it('사건의 번호를 건너뛰면 놓친 조각이 있는 것이다', () => {
    const two = run({ events: [event(1), event(2)] });
    expect(missed(two, patch(0, { events: [event(3)] }))).toBe(false);
    expect(missed(two, patch(0, { events: [event(2), event(3)] }))).toBe(false);
    expect(missed(two, patch(0))).toBe(false);
    expect(missed(two, patch(0, { events: [event(4)] }))).toBe(true);
    expect(missed(run(), patch(0, { events: [event(1)] }))).toBe(false);
  });
});

describe('차트에 넣을 것', () => {
  it('코스피는 서버가 준 선에 조각의 값을 잇는다. 분이 끝나고 2초 뒤부터 그 분의 값이다', () => {
    const say = (clock: number, KOSPI: number | null) => patch(clock, { market_pct: { KOSPI, KOSDAQ: null } });
    const read = viewOf(run({ clock: at('09:35', 30), market: [[at('09:34'), 0.1], [at('09:35'), 0.2]] }));
    const lineAfter = (...said: [number, number | null][]) =>
      said.reduce((view, [clock, pct]) => apply(view, say(clock, pct)), read).run.market.slice(1);
    expect(lineAfter([at('09:36', 1), 0.2])).toEqual([[at('09:35'), 0.2]]);
    expect(lineAfter([at('09:36', 2), 0.3], [at('09:38', 5), 0.4])).toEqual([
      [at('09:35'), 0.2], [at('09:36'), 0.3], [at('09:38'), 0.4],
    ]);
    expect(lineAfter([at('09:36', 2), null])).toEqual([[at('09:35'), 0.2]]); // 아직 모르는 값은 적지 않는다
  });

  it('차트에서는 분의 값을 그 분에 시작한 봉에 놓고, 지금 만들어지는 봉에는 마지막으로 아는 값을 둔다', () => {
    expect(marketLine([[at('09:01'), 0.1], [at('09:02'), 0.2]])).toEqual([
      [at('09:00'), 0.1], [at('09:01'), 0.2], [at('09:02'), 0.2], [at('09:03'), 0.2],
    ]);
    expect(marketLine([])).toEqual([]);
  });
});

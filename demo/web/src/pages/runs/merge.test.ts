import { describe, expect, it } from 'vitest';
import type { BarTuple, Drawings, Order, Run, RunEvent, RunPatch } from '../../api/types';
import { kstEpoch } from '../../format';
import { apply, catchUp, marketLine, missed, viewOf, withGrowing } from './merge';

const at = (hhmm: string, s = 0) => kstEpoch('2026-12-23', hhmm) + s;
const bar = (t: number, close: number): BarTuple => [t, close, close, close, close, 10, close * 10];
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
  id: 1, strategy_id: 4, name: '전략', mode: 'replay', status: 'running', status_note: '',
  day: '2026-12-23', start: '09:00',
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
    const before = viewOf(run({ events: [event(1)], orders: [order(1), order(2)] }), null);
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
    }), null);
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
    const before = viewOf(run({ events: [event(1)], orders: [order(1, { filled: 3 })] }), null);
    const after = apply(before, patch(at('09:35', 30)));
    for (const key of ['events', 'orders', 'trades', 'lights', 'drawings', 'account', 'market'] as const) {
      expect(after.run[key]).toBe(before.run[key]);
    }
    for (const key of ['growing', 'seen'] as const) expect(after[key]).toBe(before[key]);
  });

  it('조건이 모두 맞은 종목은 온 것으로 바꾸고, 오지 않았으면 그대로 둔다', () => {
    const before = viewOf(run({ met: { t: null, names: [] } }), null);
    const met = { t: at('09:36'), names: ['한미반도체'] };
    const after = apply(before, patch(at('09:36', 2), { met }));
    expect(after.run.met).toEqual(met);
    expect(apply(after, patch(at('09:36', 3))).run.met).toEqual(met);
    expect(apply(after, patch(at('09:36', 3), { met: null })).run.met).toBeNull();
  });

  it('같은 조각을 두 번 합쳐도 결과가 같다', () => {
    const p = patch(at('09:36', 3), {
      bars: [{ symbol: 'A', bar: bar(at('09:35'), 7) }, { symbol: 'A', bar: bar(at('09:36'), 8) }],
      events: [event(1)], orders: [order(1, { filled: 1 })], market_pct: { KOSPI: 0.5, KOSDAQ: null },
      drawings: drawings({ plots: [plot([[1, 10]])], highlights: [band([[1, 2]])] }),
    });
    const once = apply(viewOf(run(), null), p);
    expect(apply(once, p)).toEqual(once);
  });

  it('봉은 종목마다 마지막 것만 들고 있고, 모의투자의 봉은 모으지 않는다', () => {
    const [old, now, other] = [bar(at('09:35'), 7), bar(at('09:36'), 8), bar(at('09:35'), 9)];
    const p = patch(at('09:36'), {
      bars: [{ symbol: 'A', bar: old }, { symbol: 'A', bar: now }, { symbol: 'B', bar: other }],
    });
    expect(apply(viewOf(run(), null), p).growing).toEqual({ A: now, B: other });
    expect(apply(viewOf(run({ mode: 'paper' }), null), p).growing).toEqual({});
  });
});

describe('전부 읽는 사이에 온 조각', () => {
  it('읽은 것보다 오래된 조각에서는 봉만 꺼낸다', () => {
    const read = viewOf(run({ clock: at('09:36'), orders: [order(1, { status: 'filled' })] }), null);
    const after = catchUp(read, [
      patch(at('09:35', 50), { orders: [order(1)], bars: [{ symbol: 'A', bar: bar(at('09:35'), 7) }] }),
      patch(at('09:36'), { events: [event(1)] }),
      patch(at('09:36', 10), { orders: [order(2)] }),
    ]);
    expect(after.run.orders.map((o) => o.status)).toEqual(['filled', 'open']);
    expect(after.run.events).toHaveLength(1);
    expect(after.run.clock).toBe(at('09:36', 10));
    expect(after.growing).toEqual({ A: bar(at('09:35'), 7) });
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

describe('되감기', () => {
  const played = apply(viewOf(run(), null), patch(at('09:40', 2), {
    bars: [{ symbol: 'A', bar: bar(at('09:39'), 7) }], orders: [order(1, { filled: 10 })],
    market_pct: { KOSPI: 1.5, KOSDAQ: null },
  }));

  it('되감은 뒤에는 나중 봉이 남지 않고, 본 적 있는 체결은 시간 막대에 남는다', () => {
    const back = viewOf(run({ clock: at('09:30') }), played);
    expect(back.growing).toEqual({});
    expect(back.run.orders).toEqual([]);
    expect(back.seen.map((o) => o.t)).toEqual([at('09:35', 1)]);
  });

  it('멈춰 두고 다시 읽어도 아직 끝나지 않은 봉이 사라지지 않는다', () => {
    expect(viewOf(run({ clock: at('09:40', 2), status: 'paused' }), played).growing).toEqual(played.growing);
  });

  it('다시 돌려서 같은 시각에 같은 주문이 나오면 하나로 센다', () => {
    const back = viewOf(run({ clock: at('09:30') }), played);
    const same = order(9, { t: at('09:35', 1), filled: 10 }); // 번호는 처음부터 다시 매긴다
    expect(apply(back, patch(at('09:41'), { orders: [same] })).seen).toHaveLength(1);
  });

  it('다른 실행으로 옮기면 아무것도 가져가지 않는다', () => {
    expect(viewOf(run({ id: 2 }), played)).toMatchObject({ growing: {}, seen: [] });
  });
});

describe('차트에 넣을 것', () => {
  it('만들어지는 봉은 끝난 봉보다 나중일 때만 붙인다', () => {
    const closed = [bar(0, 1), bar(60, 2)];
    expect(withGrowing(closed, bar(120, 3))).toEqual([...closed, bar(120, 3)]);
    expect(withGrowing(closed, bar(60, 9))).toBe(closed); // 그 사이에 끝났다. 읽은 봉이 더 온전하다
    expect(withGrowing(closed, undefined)).toBe(closed);
    expect(withGrowing([], bar(0, 1))).toEqual([bar(0, 1)]);
  });

  it('코스피는 서버가 준 선에 조각의 값을 잇는다. 분이 끝나고 2초 뒤부터 그 분의 값이다', () => {
    const say = (clock: number, KOSPI: number | null) => patch(clock, { market_pct: { KOSPI, KOSDAQ: null } });
    const read = viewOf(run({ clock: at('09:35', 30), market: [[at('09:34'), 0.1], [at('09:35'), 0.2]] }), null);
    const lineAfter = (...said: [number, number | null][]) =>
      said.reduce((view, [clock, pct]) => apply(view, say(clock, pct)), read).run.market.slice(1);
    expect(lineAfter([at('09:36', 1), 0.2])).toEqual([[at('09:35'), 0.2]]);
    expect(lineAfter([at('09:36', 2), 0.3], [at('09:38', 5), 0.4])).toEqual([
      [at('09:35'), 0.2], [at('09:36'), 0.3], [at('09:38'), 0.4],
    ]);
    expect(lineAfter([at('09:36', 2), null])).toEqual([[at('09:35'), 0.2]]); // 아직 모르는 값은 적지 않는다
  });

  it('되감으면 코스피 선도 그때까지의 것으로 바뀐다', () => {
    const later = viewOf(run({ market: [[at('09:34'), 0.1], [at('09:35'), 0.2]] }), null);
    const back = viewOf(run({ clock: at('09:34', 5), market: [[at('09:34'), 0.1]] }), later);
    expect(back.run.market).toEqual([[at('09:34'), 0.1]]);
  });

  it('차트에서는 분의 값을 그 분에 시작한 봉에 놓고, 지금 만들어지는 봉에는 마지막으로 아는 값을 둔다', () => {
    expect(marketLine([[at('09:01'), 0.1], [at('09:02'), 0.2]])).toEqual([
      [at('09:00'), 0.1], [at('09:01'), 0.2], [at('09:02'), 0.2], [at('09:03'), 0.2],
    ]);
    expect(marketLine([])).toEqual([]);
  });
});

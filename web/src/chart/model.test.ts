import { describe, expect, it } from 'vitest';
import type { BarTuple, Drawings, Order, Timeframe } from '../api/types';
import { kstEpoch } from '../format';
import { alignPoints, buildModel, type ModelInput } from './model';
import { newStudy } from './studies';

/** "09:02" 나 "09:02:05" */
const at = (time: string) => kstEpoch('2026-12-24', time.slice(0, 5)) + Number(time.slice(6));
/** 09:00 부터 1분봉 count 개. i 번째 봉은 1000+i 에 끝난다 */
const bars = (count: number) =>
  Array.from({ length: count }, (_, i): BarTuple => [at('09:00') + i * 60, 1_000 + i, 1_010 + i, 990 + i, 1_000 + i, 10, 10_000]);

const plot = (over: Partial<Drawings['plots'][number]> = {}): Drawings['plots'][number] => ({
  id: 'p', name: '등락률', color: 'teal', pane: 'own', unit: 'ratio', symbol: 'A', line: 1, points: [[at('09:01'), 0.01], [at('09:02'), 0.02]], ...over,
});
type Hline = Drawings['hlines'][number];
const hline = (over: Partial<Hline>): Hline => ({ id: 'h', name: '선', color: 'red', pane: 'price', unit: 'price', symbols: ['A'], value: 1, line: 1, ...over });
const drawn = (over: Partial<Drawings>): Drawings => ({ interval: 1, plots: [], hlines: [], highlights: [], marks: [], ...over });
const order = (over: Partial<Order>): Order => ({
  id: 1, run_id: null, t: at('09:02:05'), symbol: 'A', name: '가', side: 'buy', origin: 'manual',
  limit_price: 1_000, quantity: 10, filled: 10, avg_price: 1_000, signal_price: null, status: 'filled', note: '', line: null, fills: [], fee: 0, tax: 0, pnl: null, pnl_pct: null, trigger: null, ...over,
});
const build = (over: Partial<ModelInput> = {}) => buildModel({ symbol: 'A', tf: '1m', bars: bars(10), prevClose: 990, ...over });

describe('값 목록을 봉에 맞추기', () => {
  const five = bars(5);
  const align = (points: [number, number | null][]) => [...alignPoints(five, '1m', points)];

  it('봉 안에서 나온 마지막 값을 쓴다', () => {
    const points: [number, number][] = [
      [at('09:00:10'), 1], [at('09:00:50'), 2], [at('09:01'), 3], [at('09:02'), 4], [at('09:03'), 5], [at('09:04:59'), 6],
    ];
    expect(align(points)).toEqual([2, 3, 4, 5, 6]);
  });
  it('값이 오지 않은 봉은 앞의 값을 이어 쓰고, null 이 온 봉에서는 끊긴다', () => {
    expect(align([[at('09:00'), 1], [at('09:02'), null], [at('09:04'), 9]])).toEqual([1, 1, NaN, NaN, 9]);
  });
  it('첫 값 앞과 마지막 값 뒤로는 늘이지 않는다', () => {
    expect(align([[at('09:01'), 1], [at('09:02'), 2]])).toEqual([NaN, 1, 2, NaN, NaN]);
    expect(align([])).toEqual([NaN, NaN, NaN, NaN, NaN]);
    expect(alignPoints([], '1m', [[1, 1]])).toHaveLength(0);
  });
  it('봉의 길이를 알면 값 하나를 그 봉이 끝날 때까지만 쓴다', () => {
    expect([...alignPoints(five, '1m', [[at('09:00'), 1]], 2)]).toEqual([1, 1, NaN, NaN, NaN]);
    expect([...alignPoints(five, '1m', [[at('09:00'), 1], [at('09:04'), 2]], 1)]).toEqual([1, NaN, NaN, NaN, 2]);
    expect([...alignPoints(five, '5m', [[at('09:00'), 1]], 1)].slice(0, 2)).toEqual([1, NaN]);
  });
});

describe('칸 나누기', () => {
  it('봉이 없어도 만들어진다', () => {
    const studies = [newStudy('sma'), newStudy('volume'), newStudy('macd')];
    const m = build({ bars: [], studies, drawings: drawn({ plots: [plot()], hlines: [hline({})] }), orders: [order({})] });
    expect([m.bars.length, m.levels.length, m.deals.length, m.highest]).toEqual([0, 0, 0, 0]);
    expect(m.panes.map((p) => p.unit)).toEqual(['price', 'quantity', 'macd', 'ratio']);
  });
  it('지표는 봉 위나 제 칸에, 코드의 선은 단위가 같은 칸에 놓는다', () => {
    const m = build({
      studies: [newStudy('sma', { length: 3 }), newStudy('volume'), newStudy('rsi', { length: 3 })],
      drawings: drawn({ plots: [
        plot({ id: 'a', pane: 'price', unit: 'price' }), plot({ id: 'b' }), plot({ id: 'c', name: '다른 등락률' }),
        plot({ id: 'd', unit: 'quantity' }), plot({ id: 'e', symbol: 'B' }),
      ] }),
    });
    expect(m.panes.map((p) => [p.unit, p.layers.length])).toEqual([['price', 2], ['quantity', 2], ['rsi', 1], ['ratio', 2]]);
    expect(m.panes[3]!.layers[0]!.text(0.0312)).toBe('+3.12%');
  });
  it('모르는 색 이름은 회색으로 그린다', () => {
    const m = build({ drawings: drawn({ plots: [plot({ color: 'rebeccapurple' })] }) });
    expect(m.panes[1]!.layers[0]!.lines[0]!.color).toBe('gray');
  });
  it('#RRGGBB 로 적은 색은 그대로 그리고, 형식이 틀리면 회색으로 그린다', () => {
    const colorOf = (color: string) => build({ drawings: drawn({ plots: [plot({ color })] }) }).panes[1]!.layers[0]!.lines[0]!.color;
    expect(colorOf('#1E88E5')).toBe('#1E88E5');
    expect(colorOf('#fdd835')).toBe('#fdd835');
    expect(['#12', '#GGGGGG', '1E88E5', '#1E88E5FF', ''].map(colorOf)).toEqual(['gray', 'gray', 'gray', 'gray', 'gray']);
  });
});

describe('코드가 그린 구간과 선', () => {
  const m = build({
    drawings: drawn({
      highlights: [
        {
          id: 'g', name: '급등', color: 'yellow', symbol: 'A', line: 1,
          ranges: [[at('09:02'), at('09:04')], [at('08:00'), at('08:30')], [at('09:08'), at('10:00')]],
        },
        { id: 'x', name: '남의 것', color: 'yellow', symbol: 'B', line: 1, ranges: [[at('09:02'), at('09:04')]] },
      ],
      marks: [
        { id: 'm', name: '신호', color: 'orange', symbol: 'A', line: 1, times: [at('09:03'), at('09:07'), at('20:00')] },
        { id: 'n', name: '돌파', color: 'teal', symbol: 'A', line: 2, times: [at('09:01'), at('09:05')] },
      ],
      hlines: [
        hline({ id: 'far', value: 9_000 }), hline({ id: 'ratio', pane: 'own', unit: 'ratio', symbols: ['A', 'B'], value: 0.03 }),
        hline({ id: 'other', symbols: ['B'] }), hline({ id: 'homeless', pane: 'own', unit: 'number', value: 70 }),
      ],
      plots: [plot()],
    }),
  });
  it('구간은 걸친 봉 번호로 바꾸고, 봉이 없는 구간은 버린다', () => expect(m.bands.map((b) => [b.from, b.to])).toEqual([[2, 4], [8, 9]]));
  it('긴 봉 하나에 구간이 여럿 들면 겹쳐 칠하지 않게 하나로 잇는다', () => {
    const bandsOn = (tf: Timeframe, starts: number[], ranges: [number, number][]) => build({
      tf, bars: starts.map((t): BarTuple => [t, 1, 1, 1, 1, 1, 1]),
      drawings: drawn({ highlights: [{ id: 'g', name: '급등', color: 'yellow', symbol: 'A', line: 1, ranges }] }),
    }).bands.map((b) => [b.from, b.to]);
    const on = (day: string, time: string) => kstEpoch(`2026-12-${day}`, time);
    expect(bandsOn('1d', [on('22', '09:00'), on('23', '09:00'), on('24', '09:00')], [
      [on('22', '10:00'), on('22', '10:05')], [on('22', '11:00'), on('22', '11:10')],
      [on('24', '13:00'), on('24', '13:00')], [on('24', '14:00'), on('24', '14:30')],
    ])).toEqual([[0, 0], [2, 2]]);
    expect(bandsOn('30m', [at('09:00'), at('09:30'), at('10:00')], [[at('09:20'), at('09:40')], [at('09:50'), at('10:10')]])).toEqual([[0, 2]]);
  });
  it('표시는 그 시각이 속한 봉에 붙이고, 종류가 섞여도 왼쪽부터 늘어놓는다', () => {
    expect(m.marks.map((k) => [k.index, k.name, k.since])).toEqual([[1, '돌파', Infinity], [3, '신호', Infinity], [5, '돌파', 4], [7, '신호', 4]]);
  });
  it('긴 봉 하나에 같은 표시가 여러 번 들면 하나만 찍는다. 빈자리를 쌓을 만큼 남기지 않는다', () => {
    const mark = (name: string, times: number[]) => ({ id: name, name, color: 'red', symbol: 'A', line: 1, times });
    const half = Array.from({ length: 2 }, (_, i): BarTuple => [at('09:00') + i * 1_800, 1, 1, 1, 1, 1, 1]);
    const marks = [mark('돌파', [at('09:01'), at('09:07'), at('09:20'), at('09:31')])];
    const on = (more: Drawings['marks'] = []) => build({ tf: '30m', bars: half, drawings: drawn({ marks: [...marks, ...more] }) });
    expect(on().marks.map((k) => [k.index, k.since])).toEqual([[0, Infinity], [1, 1]]);
    expect([on().stacked, on([mark('급등', [at('09:02'), at('09:03')])]).stacked]).toEqual([1, 2]);
  });
  it('가로선은 단위가 같은 칸에 긋고, 그런 칸이 없으면 뺀다', () => expect(m.levels.map((l) => [l.id, l.pane])).toEqual([['far', 0], ['ratio', 1]]));
  it('5분봉 전략을 1분봉에 겹치면 구간은 마지막 분까지, 표시는 조건을 알게 된 분에 붙는다', () => {
    const five = build({
      drawings: drawn({
        interval: 5,
        highlights: [{ id: 'g', name: '급등', color: 'yellow', symbol: 'A', line: 1, ranges: [[at('09:00'), at('09:00')]] }],
        marks: [{ id: 'm', name: '신호', color: 'orange', symbol: 'A', line: 1, times: [at('09:00'), at('09:05')] }],
      }),
    });
    expect(five.bands.map((b) => [b.from, b.to])).toEqual([[0, 4]]);
    expect(five.marks.map((k) => k.index)).toEqual([4, 9]);
  });
});

it('주·월·년 봉은 전일 종가를 받아도 바로 앞 봉과 견준다', () => {
  const week = (day: string, close: number): BarTuple => [kstEpoch(day, '09:00'), close, close, close, close, 1, 1];
  const list = [week('2026-12-14', 100), week('2026-12-21', 110)];
  expect([...build({ tf: '1w', bars: list, prevClose: 108 }).base]).toEqual([NaN, 100]);
});

describe('주문 표시', () => {
  it('같은 봉의 같은 방향은 먼저 체결된 것부터 하나로 묶고 수량으로 평균한다', () => {
    const m = build({ orders: [
      order({ id: 2, filled: 30, avg_price: 1_004, t: at('09:02:40') }), order({ id: 1, filled: 10, avg_price: 1_000 }),
      order({ id: 3, side: 'sell', t: at('09:02:50') }),
      order({ id: 4, status: 'open', filled: 0, avg_price: null }), order({ id: 5, symbol: 'B' }), order({ id: 6, t: at('08:59') }),
    ] });
    expect(m.deals.map((d) => [d.index, d.side, d.price, d.orders.map((o) => o.id)])).toEqual([[2, 'buy', 1_003, [1, 2]], [2, 'sell', 1_000, [3]]]);
  });
  it('체결 시각이 있으면 주문 시각 대신 쓴다', () => {
    const m = build({ orders: [order({ fills: [{ t: at('09:05:01'), price: 1_000, quantity: 10, basis: 'book' }] })] });
    expect(m.deals[0]!.index).toBe(5);
  });
  it('봉보다 먼저 온 체결은 다음 자리에, 한참 뒤의 체결은 그리지 않는다', () => {
    const m = build({ orders: [order({ id: 1, t: at('09:10:02') }), order({ id: 2, t: at('09:30') })] });
    expect(m.deals.map((d) => d.index)).toEqual([10]);
  });
  it('주봉과 월봉에서는 그 주와 그달의 봉에 붙는다', () => {
    const on = (days: string[], fills: string[], tf: Timeframe) => build({
      tf, bars: days.map((d): BarTuple => [kstEpoch(d, '09:00'), 1, 1, 1, 1, 1, 1]), orders: fills.map((d, id) => order({ id, t: kstEpoch(d, '14:00') })),
    }).deals.map((d) => [d.index, d.orders.length]);
    expect(on(['2026-12-07', '2026-12-14', '2026-12-21'], ['2026-12-14', '2026-12-18', '2026-12-24'], '1w')).toEqual([[1, 2], [2, 1]]);
    expect(on(['2026-11-01', '2026-12-01'], ['2026-11-30', '2026-12-24'], '1mo')).toEqual([[0, 1], [1, 1]]);
  });
  it('틱에서는 주문이 체결된 초의 마지막 체결에 붙는다. 뒤로 체결이 없어도 그린다', () => {
    const ticks = [at('09:02:04'), at('09:02:05'), at('09:02:05') + 0.0001, at('09:02:09')].map((t): BarTuple => [t, 1, 1, 1, 1, 1, 1]);
    const index = (time: string) => build({ tf: 'tick', bars: ticks, orders: [order({ t: at(time) })] }).deals.map((d) => d.index);
    expect(['09:02:03', '09:02:05', '09:02:07', '09:02:09', '10:30:00'].map(index)).toEqual([[], [2], [2], [3], [3]]);
  });
});

describe('디버거가 멈춘 시각', () => {
  const orders = [order({ id: 1, t: at('09:02:05') }), order({ id: 2, t: at('09:07:05') })];
  it('흐리게만 할 때는 봉을 모두 두고, 끝난 마지막 봉을 가리킨다', () => {
    const m = build({ cursor: at('09:05:02'), orders });
    expect([m.bars.length, m.cursor?.index, m.deals.length]).toEqual([10, 4, 2]);
  });
  it('감출 때는 끝나지 않은 봉, 뒤의 주문, 뒤의 비교 값을 모두 뺀다', () => {
    const compare: ModelInput['compare'] = { name: '코스피', points: [[at('09:01'), 0.5], [at('09:08'), 9]] };
    const m = build({ cursor: at('09:05:02'), hideAfterCursor: true, orders, studies: [newStudy('sma', { length: 2 })], compare });
    expect([m.bars.length, m.cursor?.index, m.deals.length, m.highest]).toEqual([5, 4, 1, 1_014]);
    expect(m.panes[0]!.layers[0]!.lines[0]!.values).toHaveLength(5);
    expect([...m.compare!.lines[0]!.values]).toEqual([NaN, 0.5, NaN, NaN, NaN]);
    expect(m.base.at(-1)).toBe(990);
  });
  it('첫 봉이 끝나기 전이면 봉이 하나도 없다', () => {
    const m = build({ cursor: at('09:00:30'), hideAfterCursor: true });
    expect([m.bars.length, m.cursor?.index]).toEqual([0, -1]);
  });
});

describe('지금 가격으로 보여 줄 봉', () => {
  it('멈춰 있으면 멈춘 봉이고, 아직 끝난 봉이 없으면 없다', () => {
    const now = (over: Partial<ModelInput>) => build(over).now;
    expect(now({})).toBe(9);
    expect(now({ cursor: at('09:04') })).toBe(3);
    expect(now({ cursor: at('09:04'), hideAfterCursor: true })).toBe(3);
    expect(now({ cursor: at('09:00') })).toBe(-1);
    expect(now({ bars: [] })).toBe(-1);
  });
});

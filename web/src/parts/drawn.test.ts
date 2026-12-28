import { describe, expect, it } from 'vitest';
import type { Drawings, Order } from '../api/types';
import { dealtOn, drawnOn } from './drawn';

const drawings: Drawings = {
  interval: 1,
  plots: [
    {
      id: 'plot3', name: '20봉 최고가', color: 'purple', pane: 'price', unit: 'price', symbol: '042700', line: 23,
      points: [[60, 100], [120, null]],
    },
    {
      id: 'plot4', name: '평균 거래량', color: 'teal', pane: 'own', unit: 'quantity', symbol: '000660', line: 24,
      points: [[60, 5]],
    },
  ],
  hlines: [
    {
      id: 'hline1', name: '기준', color: 'gray', pane: 'price', unit: 'price', symbols: ['000660', '042700'],
      value: 70_000, line: 20,
    },
  ],
  highlights: [
    { id: 'highlight1', name: 'trigger', color: 'yellow', symbol: '000660', line: 22, ranges: [[60, 180], [600, 600]] },
    { id: 'highlight1', name: 'trigger', color: 'yellow', symbol: '042700', line: 22, ranges: [[60, 60]] },
  ],
  marks: [{ id: 'mark1', name: '돌파', color: 'red', symbol: '042700', line: 21, times: [60, 120, 900] }],
};

describe('차트 하나에 코드가 그린 것', () => {
  it('그 종목의 것만 코드에 적힌 순서로 준다', () => {
    expect(drawnOn(drawings, '042700').map((d) => [d.lines, d.shape, d.name])).toEqual([
      [[20], 'level', '기준'],
      [[21], 'dot', '돌파'],
      [[22], 'band', 'trigger'],
      [[23], 'line', '20봉 최고가'],
    ]);
    expect(drawnOn(drawings, '000660').map((d) => d.id)).toEqual(['hline1', 'highlight1', 'plot4']);
    expect(drawnOn(drawings, '005930')).toEqual([]);
  });

  it('구간과 점은 나온 횟수를 세고 선은 세지 않는다', () => {
    const times = Object.fromEntries(drawnOn(drawings, '042700').map((d) => [d.id, d.times]));
    expect(times).toEqual({ hline1: null, mark1: 3, highlight1: 1, plot3: null });
  });
});

describe('차트 하나에서 사고판 것', () => {
  const order = (side: Order['side'], line: number | null, filled = 10, symbol = '042700') =>
    ({ side, line, filled, symbol }) as Order;

  it('체결된 것만 세고, 판 까닭이 여럿이면 줄을 모두 적는다', () => {
    const orders = [
      order('buy', 17), order('buy', 17), order('buy', 17, 0), order('sell', 20), order('sell', 19), order('sell', 20),
      order('buy', 17, 10, '000660'),
    ];
    const dealt = dealtOn(orders, '042700').map((d) => [d.shape, d.times, d.lines]);
    expect(dealt).toEqual([['buy', 2, [17]], ['sell', 3, [19, 20]]]);
  });

  it('손으로 낸 주문은 코드의 줄이 없고, 사기만 했으면 매도는 없다', () => {
    expect(dealtOn([order('buy', null)], '042700')).toMatchObject([{ shape: 'buy', times: 1, lines: [] }]);
    expect(dealtOn([], '042700')).toEqual([]);
  });
});

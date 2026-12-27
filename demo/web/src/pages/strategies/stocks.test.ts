import { describe, expect, it } from 'vitest';
import type { Card, Chip, StrategySymbol } from '../../api/types';
import { followsChart, slotsOf } from './stocks';

const stock = (symbol: string, role: StrategySymbol['role']): StrategySymbol =>
  ({ symbol, name: symbol, market: 'KOSPI', role });
const names = (slots: StrategySymbol[][]) => slots.map((s) => s.map((x) => x.symbol));

describe('차트 자리', () => {
  const [a, b] = [stock('A', 'watch'), stock('B', 'trade')];

  it('조건을 보는 종목과 사고파는 종목을 나란히 놓는다', () => {
    expect(names(slotsOf([a, b, stock('C', 'trade')], 2))).toEqual([['A'], ['B', 'C']]);
  });
  it('한쪽뿐이면 첫 종목과 나머지로 나눈다', () => {
    expect(names(slotsOf([b, stock('C', 'trade'), stock('D', 'trade')], 2))).toEqual([['B'], ['C', 'D']]);
  });
  it('자리가 하나거나 종목이 하나면 한 자리에 모두 담는다', () => {
    expect(names(slotsOf([a, b], 1))).toEqual([['A', 'B']]);
    expect(names(slotsOf([b], 2))).toEqual([['B']]);
    expect(slotsOf([], 2)).toEqual([]);
  });
});

const card = (section: Card['section'], ...parts: Card['parts']) => ({ section, parts }) as Card;
const chip = (text: string) => ({ text, kind: 'stock' }) as Chip;

it('종목을 정하지 않은 코드만 차트의 종목을 따라간다', () => {
  expect(followsChart([card('stocks', '차트에 띄운 종목'), card('chart', chip('노란색'))])).toBe(true);
  expect(followsChart([card('stocks', '살펴보는 종목: ', chip('SK하이닉스')), card('stocks', '사고파는 종목: 공급사 17개')])).toBe(false);
  expect(followsChart([])).toBe(false);
});

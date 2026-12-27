import { describe, expect, it } from 'vitest';
import type { DailyRow, Epoch, Quote } from '../../api/types';
import { kstEpoch } from '../../format';
import { bands, closeOf, liveDaily, portion, strengthOf, strengthRange, strengthTicks } from './flow';

describe('가격대 묶기', () => {
  const rows = [105, 104, 103, 102, 101].map((price, i) => ({ price, buy: i + 1, sell: 10 * (i + 1) }));
  it('줄 수가 넉넉하면 가격 하나가 한 줄이다', () => {
    expect(bands(rows, 5)).toHaveLength(5);
    expect(bands(rows, 5)[0]).toEqual({ low: 105, high: 105, buy: 1, sell: 10 });
  });
  it('넘치면 이웃끼리 묶고 수량의 합은 그대로다', () => {
    expect(bands(rows, 3)).toEqual([
      { high: 105, low: 104, buy: 3, sell: 30 }, { high: 103, low: 102, buy: 7, sell: 70 },
      { high: 101, low: 101, buy: 5, sell: 50 },
    ]);
  });
  it('체결이 없으면 줄도 없다', () => expect(bands([], 20)).toEqual([]));
});

describe('체결강도의 축', () => {
  const at = (...values: number[]): [Epoch, number][] => values.map((v, i) => [i * 300, v]); // 5분마다
  it('처음 10분에 튄 값은 축을 정하는 데 쓰지 않는다', () => {
    expect(strengthRange(at(900, 400, 120, 110, 90))).toEqual([80, 130]);
  });
  it('100% 선은 언제나 축 안에 있다', () => {
    expect(strengthRange(at(0, 0, 40, 50))).toEqual([40 - 10, 110]);
    const [low, high] = strengthRange(at(0, 0, 300, 400));
    expect(low).toBeLessThan(100);
    expect(high).toBeGreaterThan(400);
  });
  it('장이 막 열려 10분이 안 지났으면 있는 값으로 정한다', () => {
    expect(strengthRange(at(150))).toEqual([90, 160]);
  });
  it('축은 0 아래로 내려가지 않는다', () => expect(strengthRange(at(0, 0, 3, 4))[0]).toBe(0));
  it('눈금은 서너 개이고 100% 선과 겹치지 않는다', () => {
    expect(strengthTicks(82, 239)).toEqual([150, 200]);
    expect(strengthTicks(20, 112)).toEqual([25, 50, 75]);
    expect(strengthTicks(0, 5_000).length).toBeLessThanOrEqual(6);
  });
});

describe('오늘이면 지금 시세로 바꾸는 값', () => {
  const row = (day: string, close: number): DailyRow =>
    ({ day, open: 100, high: 110, low: 90, close, change_pct: 1, volume: 10, value: 1_000 });
  const rows = [row('2026-12-24', 101), row('2026-12-23', 99)];
  const now: Quote = {
    symbol: '000660', name: '', market: 'KOSPI', price: 120, prev_close: 99, change: 21, change_pct: 21.2,
    open: 100, high: 121, low: 90, volume: 50, value: 5_500, strength: 110, market_cap: 0,
    t: kstEpoch('2026-12-24', '10:30'), limit: null, upper_limit: null, lower_limit: null,
  };
  it('일별 표의 오늘 줄은 지금 시세로 바뀌고 지난 날은 그대로다', () => {
    const [today, before] = liveDaily(rows, now);
    expect(today).toEqual({
      day: '2026-12-24', open: 100, high: 121, low: 90, close: 120, change_pct: 21.2, volume: 50, value: 5_500,
    });
    expect(before).toBe(rows[1]);
  });
  it('오늘 체결이 아직 없으면 아무 줄도 바꾸지 않는다', () => {
    expect(liveDaily(rows, { ...now, t: null, open: null, high: null, low: null })).toEqual(rows);
  });
  it('마지막 가격과 체결강도도 오늘이면 지금 값, 지난 날이면 그날 끝의 값이다', () => {
    const on = (day: string, ...strength: number[]) => ({
      day, daily: rows, strength: strength.map((v, i): [Epoch, number] => [i, v]),
      sides: { buy: 0, sell: 0 }, by_price: [], big: [],
    });
    const [today, before, none] = [on('2026-12-24', 90, 95), on('2026-12-23', 80, 85), on('2026-12-22')];
    expect([today, before, none].map((flow) => closeOf(flow, now))).toEqual([120, 99, null]);
    expect([today, before, none].map((flow) => strengthOf(flow, now))).toEqual([110, 85, null]);
  });
});

it('전체가 0 이면 비율도 0 이다', () => {
  expect([portion(1, 4), portion(0, 0)]).toEqual([25, 0]);
});

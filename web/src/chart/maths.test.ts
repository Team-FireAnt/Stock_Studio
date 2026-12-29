import { describe, expect, it } from 'vitest';
import type { BarTuple } from '../api/types';
import { bollinger, ema, macd, rsi, sma, stdev, vwap } from './maths';

/**
 * 계산만 보려고 지어낸 1분봉 종가 40개. 실제 시세가 아니다.
 * 기준값은 점화식을 쓰지 않고, 정의를 풀어 쓴 가중합을 파이썬의 분수로 계산한 것이다.
 */
const CLOSES = [
  168000, 168000, 168000, 168100, 168100, 168000, 168000, 168000, 168000, 167900, 167900, 168000, 167900, 168000, 168000, 167800, 167900, 168000, 168000, 168400,
  168800, 169500, 170400, 171300, 172300, 173300, 174200, 175100, 175800, 176600, 177000, 177200, 177200, 177200, 177300, 177100, 177300, 177200, 177300, 177200,
];

/** 값이 처음 나오는 봉이 first 이고, 적은 봉의 값이 기준값과 같은지 본다. */
function check(got: Float64Array, first: number, expected: Record<number, number>) {
  expect(got).toHaveLength(CLOSES.length);
  expect(got.findIndex((v) => !Number.isNaN(v))).toBe(first);
  expect(got.slice(first).every(Number.isFinite)).toBe(true);
  for (const [i, v] of Object.entries(expected)) expect(got[Number(i)]).toBeCloseTo(v, 4);
}

describe('기준값과 견주기', () => {
  it('이동평균', () => check(sma(CLOSES, 5), 4, { 4: 168040, 21: 168540, 39: 177220 }));
  it('지수이동평균은 처음 n개의 평균에서 시작한다', () => check(ema(CLOSES, 10), 9, { 9: 168010, 10: 167990, 25: 170431.615018, 39: 176692.455398 }));
  it('표준편차는 n 으로 나눈다', () => check(stdev(CLOSES, 20), 19, { 19: 114.017543, 28: 2663.996059, 39: 2881.193329 }));
  it('볼린저밴드', () => {
    const band = bollinger(CLOSES, 20, 2);
    check(band.upper, 19, { 28: 175252.992117 });
    check(band.middle, 19, { 28: 169925 });
    check(band.lower, 19, { 28: 164597.007883 });
  });
  it('RSI', () => check(rsi(CLOSES, 14), 14, { 14: 50, 15: 36.792453, 25: 95.388114, 39: 89.932651 }));
  it('MACD', () => {
    const got = macd(CLOSES, 12, 26, 9);
    check(got.line, 25, { 25: 1468.715755, 30: 2477.075208, 39: 2291.521263 });
    check(got.signal, 33, { 33: 2208.648034, 34: 2299.699786, 39: 2386.999906 });
    check(got.gap, 33, { 39: 2291.521263 - 2386.999906 });
  });
});

describe('값이 모자라거나 치우친 때', () => {
  it('봉이 n개보다 적으면 모두 값없음이다', () => {
    const few = CLOSES.slice(0, 3);
    const all = [sma(few, 5), ema(few, 5), stdev(few, 5), rsi(few, 5), macd(few, 2, 5, 3).line, bollinger(few, 5, 2).upper];
    for (const got of all) expect([...got]).toEqual([NaN, NaN, NaN]);
    expect(sma([], 5)).toHaveLength(0);
    expect(rsi([], 5)).toHaveLength(0);
  });

  it('RSI 는 오르기만 하면 100, 내리기만 하면 0, 그대로면 50 이다', () => {
    expect(rsi([1, 2, 3, 4], 2).at(-1)).toBe(100);
    expect(rsi([4, 3, 2, 1], 2).at(-1)).toBe(0);
    expect(rsi([7, 7, 7, 7], 2).at(-1)).toBe(50);
  });

  it('지수이동평균은 앞쪽의 값없음을 건너뛰고 시작한다', () => {
    expect([...ema([NaN, NaN, 2, 4, 9], 2)]).toEqual([NaN, NaN, NaN, 3, 7]);
  });
});

describe('VWAP', () => {
  /** 지어낸 체결로 만든 12-23 의 마지막 세 봉과 12-24 의 첫 네 봉. 실제 시세가 아니다 */
  const bars: BarTuple[] = [
    [1798006680, 167800, 167900, 167700, 167800, 645, 108232900], [1798006740, 167800, 167900, 167700, 167700, 628, 105393700],
    [1798007400, 167800, 167800, 167800, 167800, 11089, 1860734200], [1798070400, 167800, 167900, 167800, 167800, 29385, 4933117300],
    [1798070460, 167900, 167900, 167700, 167700, 5945, 997504200], [1798070520, 167800, 167800, 167600, 167800, 3968, 665639600],
    [1798070580, 167700, 167800, 167600, 167700, 3467, 581518900],
  ];

  it('날마다 새로 시작하고, 앞이 잘린 첫날은 계산하지 않는다', () => {
    const got = vwap(bars, [0, 3], '1m');
    expect([...got.slice(0, 3)]).toEqual([NaN, NaN, NaN]);
    [167878.75787, 167863.614492, 167852.335997, 167842.394481].forEach((v, i) => expect(got[3 + i]).toBeCloseTo(v, 4));
  });

  it('여러 날을 묶은 봉에는 없고, 틱은 첫날의 앞이 잘렸다고 본다', () => {
    expect([...vwap(bars, [0, 1, 2, 3, 4, 5, 6], '1w')].every(Number.isNaN)).toBe(true);
    expect([...vwap(bars.slice(3), [0], 'tick')].every(Number.isNaN)).toBe(true);
    expect(vwap(bars, [0, 3], 'tick')[4]).toBeCloseTo(167863.614492, 4);
  });

  it('거래가 없는 봉에서는 앞의 값을 이어 간다', () => {
    const still: BarTuple[] = [bars[3]!, [1798070460, 167800, 167800, 167800, 167800, 0, 0]];
    const got = vwap(still, [0], '1m');
    expect(got[1]).toBe(got[0]);
    expect([...vwap([[1798070400, 100, 100, 100, 100, 0, 0]], [0], '1m')]).toEqual([NaN]);
  });
});

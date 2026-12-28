import { expect, it } from 'vitest';
import type { Quote } from '../../api/types';
import { newer } from './quotes';

const quote = (t: number | null, volume: number) => ({ symbol: '000660', t, volume }) as Quote;

it('먼저 떠난 순위 응답이 늦게 도착해도 가격이 뒤로 가지 않는다', () => {
  const live = quote(600, 1_200);
  expect(newer(quote(600, 1_100), live)).toBe(live);
  expect(newer(quote(540, 1_500), live)).toBe(live);
});
it('순위에 담긴 시세가 더 새것이면 그것을 쓴다', () => {
  const read = quote(660, 1_300);
  expect(newer(read, quote(600, 1_200))).toBe(read);
  expect(newer(read, undefined)).toBe(read);
});
it('날이 바뀌면 거래량이 적어도 새날의 시세다', () => {
  const read = quote(90_000, 10);
  expect(newer(read, quote(600, 9_000_000))).toBe(read);
  expect(newer(quote(null, 0), quote(600, 5))).toEqual(quote(600, 5));
});

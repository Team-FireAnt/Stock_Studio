import { expect, it } from 'vitest';
import { risenIn } from './themes';

it('시세가 있는 종목만 세고, 하나도 없으면 0종목이라고 적지 않는다', () => {
  expect(risenIn({ up: 1, total: 2 })).toBe('시세가 있는 2종목 가운데 1종목이 올랐어요.');
  expect(risenIn({ up: 0, total: 2 })).toBe('시세가 있는 2종목 가운데 0종목이 올랐어요.');
  expect(risenIn({ up: 0, total: 0 })).toBe('등락률을 아는 종목이 없어요.');
});

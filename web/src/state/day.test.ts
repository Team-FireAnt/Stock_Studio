import { expect, it } from 'vitest';
import { kstEpoch } from '../format';
import { nameDay } from './day';

const SHOWN = '2026-12-24';

it('보이는 시세가 한국의 오늘 것일 때만 오늘이라고 부른다', () => {
  const today = { today: true, short: '오늘', on: '오늘' };
  expect(nameDay(SHOWN, kstEpoch(SHOWN, '00:00'))).toEqual(today);
  expect(nameDay(SHOWN, kstEpoch(SHOWN, '23:59'))).toEqual(today);
});

it('쉬는 날과 장이 열리기 전에는 날짜로 부른다', () => {
  const past = { today: false, short: '12월 24일', on: '12월 24일에' };
  expect(nameDay(SHOWN, kstEpoch('2026-12-25', '00:00'))).toEqual(past);
  expect(nameDay(SHOWN, kstEpoch('2026-12-28', '08:30'))).toEqual(past);
});

it('보이는 시세보다 앞선 날도 날짜로 부른다. 지난 날의 재생이 그렇다', () => {
  expect(nameDay('2026-12-23', kstEpoch(SHOWN, '11:00')).short).toBe('12월 23일');
});

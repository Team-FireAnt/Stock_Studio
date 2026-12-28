import { expect, it } from 'vitest';
import type { Trade } from '../api/types';
import { kstEpoch } from '../format';
import { averagePrice, clockFor } from './trades';

const trade = (buy_t: number, sell_t: number | null) => ({ buy_t, sell_t }) as Trade;
const at = (day: string, time: string) => kstEpoch(day, time);

it('여러 호가에 걸쳐 체결된 평균 가격만 소수 한 자리를 적는다', () => {
  expect(averagePrice(173_200)).toBe('173,200원');
  expect(averagePrice((173_200 * 2 + 173_300) / 3)).toBe('173,233.3원');
  expect(averagePrice(null)).toBe('–');
});

it('모두 같은 날의 거래면 날짜 대신 초를 적는다', () => {
  const morning = at('2026-11-30', '09:49') + 2;
  const next = at('2026-12-01', '10:01') + 50;
  expect(clockFor([trade(morning, null)])(morning)).toBe('09:49:02');
  expect(clockFor([trade(morning, null), trade(next, null)])(morning)).toBe('11-30 09:49');
  expect(clockFor([trade(morning, next)])(next)).toBe('12-01 10:01'); // 산 날과 판 날이 다르다
});

import { expect, it } from 'vitest';
import { kstEpoch } from '../../format';
import { barClose, frameFor } from './tradeView';

const at = (time: string) => kstEpoch('2026-11-30', time);

it('시각이 들어 있는 봉의 끝을 찾는다', () => {
  expect(barClose(at('10:01') + 50, '1m')).toBe(at('10:02'));
  expect(barClose(at('10:01') + 50, '5m')).toBe(at('10:05'));
  expect(barClose(at('10:05'), '5m')).toBe(at('10:10')); // 정각의 체결은 새 봉에 든다
  expect(barClose(at('10:01'), '30m', 2)).toBe(at('11:30')); // 두 봉 더 뒤
  expect(() => barClose(at('10:01'), '1d')).toThrow(RangeError);
});

it('산 때와 판 때가 함께 보이는 봉을 고른다', () => {
  expect(frameFor({ buy_t: at('09:49') }, at('10:01'))).toBe('1m');
  expect(frameFor({ buy_t: at('09:49') }, at('11:00'))).toBe('5m');
  expect(frameFor({ buy_t: at('09:10') }, at('09:10') + 86_400)).toBe('30m');
});

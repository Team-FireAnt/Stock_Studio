import { describe, expect, it } from 'vitest';
import { num, short, signedWon, won } from './format';

describe('큰 수를 짧게', () => {
  it.each([
    [0, '0'], [9_999, '9,999'], [10_000, '1만'], [12_345, '1.2만'], [2_600_000, '260만'],
    [123_456_789, '1.2억'], [321_000_000_000, '3,210억'], [1_234_000_000_000, '1.2조'], [56_700_000_000_000, '57조'], [-15_000, '−1.5만'],
  ])('%d → %s', (v, text) => expect(short(v)).toBe(text));

  it.each([
    [99_999_999, '1억'], [99_994_999, '9,999만'], [99_995_000, '1억'], [999_999, '100만'], [994_999, '99.5만'],
    [999_990_000_000, '1조'], [999_940_000_000, '9,999억'], [9_990_000_000, '99.9억'], [9_999_999_999, '100억'], [9_999_999_999_999, '10조'], [9_999.6, '1만'],
  ])('단위의 바로 아래 %d → %s', (v, text) => expect(short(v)).toBe(text));

  it('커질수록 작게 적히는 일이 없다', () => {
    const size = { 만: 1e4, 억: 1e8, 조: 1e12 } as Record<string, number>;
    const read = (text: string) => Number(text.replace(/[^\d.]/g, '')) * (size[text.at(-1)!] ?? 1);
    let last = 0;
    for (let v = 1; v < 1e14; v = Math.ceil(v * 1.0007)) {
      const now = read(short(v));
      expect(now, String(v)).toBeGreaterThanOrEqual(last);
      expect(Math.abs(now - v) / v, String(v)).toBeLessThan(0.05);
      last = now;
    }
  }, 30_000);
});

it('0 으로 반올림되는 금액에는 부호를 붙이지 않는다', () => {
  expect([won(-0.4), won(-0), num(-0.2), signedWon(-0.3), signedWon(0.4), short(-0.3)]).toEqual(['0원', '0원', '0', '0원', '0원', '0']);
  expect([won(-3), signedWon(-3), signedWon(0.5), signedWon(-1_234.6)]).toEqual(['-3원', '−3원', '+1원', '−1,235원']);
});

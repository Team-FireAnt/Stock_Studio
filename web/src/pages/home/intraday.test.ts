import { describe, expect, it } from 'vitest';
import { dayPath, HEIGHT, MINUTES, pointAt, rangeOf, xOf, yOf } from './intraday';

const OPEN = 1_798_070_400; // 2026-12-24 09:00
const line = (...values: number[]): [number, number][] => values.map((v, i) => [OPEN + i * 60, v]);

describe('하루의 선', () => {
  it('두 시장이 같은 눈금을 쓰고 0 은 언제나 보인다', () => {
    expect(rangeOf([line(0.2, 1.5), line(0.4, 0.9)])).toEqual([0, 1.5]);
    expect(rangeOf([line(-0.8, -2)])).toEqual([-2, 0]);
  });
  it('거의 움직이지 않은 날에는 눈금을 더 좁히지 않는다', () => {
    const [low, high] = rangeOf([line(0.01, 0.03)]);
    expect(high - low).toBeCloseTo(0.5);
    expect(rangeOf([])).toEqual([-0.25, 0.25]);
  });
  it('높은 값이 위에 있고 위아래 끝이 잘리지 않는다', () => {
    const range = rangeOf([line(-1, 3)]);
    expect(yOf(3, range)).toBeGreaterThan(0);
    expect(yOf(3, range)).toBeLessThan(yOf(0, range));
    expect(yOf(-1, range)).toBeLessThan(HEIGHT);
  });
  it('x 는 장이 열린 뒤의 분이라 장중에는 오른쪽이 비어 있다', () => {
    expect(xOf(OPEN + 195 * 60, OPEN)).toBe(MINUTES / 2);
    expect(xOf(OPEN + 391 * 60, OPEN)).toBe(MINUTES);
    expect(dayPath(line(0, 1), OPEN, [0, 1]).line).toBe('M0 96.00L1 4.00');
    expect(dayPath([], OPEN, [0, 1]).line).toBe('');
  });
  it('가리킨 자리의 값을 찾고, 아직 오지 않은 시각이면 마지막 값을 준다', () => {
    const day = line(0.1, 0.2, 0.3);
    expect(pointAt(day, OPEN, 1 / MINUTES)).toEqual([OPEN + 60, 0.2]);
    expect(pointAt(day, OPEN, 0.9)).toEqual([OPEN + 120, 0.3]);
    expect(pointAt([], OPEN, 0.5)).toBeUndefined();
  });
});

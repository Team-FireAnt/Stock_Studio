import { expect, it } from 'vitest';
import { sparkPath } from './spark';

const ys = (line: string) => [...line.matchAll(/ ([\d.]+)/g)].map((m) => Number(m[1]));

it('오르기만 한 날은 0 이 맨 아래, 내리기만 한 날은 맨 위에 온다', () => {
  expect(sparkPath([1, 2, 3], 80, 28).zero).toBe(26.5);
  expect(sparkPath([-1, -2], 80, 28).zero).toBe(1.5);
});
it('0 보다 큰 값은 기준선 위에, 작은 값은 아래에 그린다', () => {
  const { line, zero } = sparkPath([2, 0, -2], 80, 28);
  const [up, flat, down] = ys(line);
  expect(up).toBeLessThan(zero);
  expect(flat).toBe(zero);
  expect(down).toBeGreaterThan(zero);
});
it('값이 없거나 하나이거나 모두 0 이어도 좌표가 숫자다', () => {
  expect(sparkPath([], 80, 28)).toEqual({ line: '', zero: 14 });
  expect(sparkPath([0, 0], 80, 28).line).toBe('M1.5 14.0L78.5 14.0');
  expect(sparkPath([5], 80, 28).line).not.toContain('NaN');
});

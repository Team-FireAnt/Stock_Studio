import { describe, expect, it } from 'vitest';
import { monthOf, shiftMonth, weeksOf } from './calendar';

describe('달력', () => {
  it('달을 앞뒤로 옮기고 해를 넘긴다', () => {
    expect(monthOf('2026-12-29')).toBe('2026-12');
    expect(shiftMonth('2026-12', 1)).toBe('2027-01');
    expect(shiftMonth('2026-01', -1)).toBe('2025-12');
  });
  it('그 달의 날을 일요일부터 한 주씩 놓는다', () => {
    const weeks = weeksOf('2026-12'); // 12월 1일은 화요일이다
    expect(weeks[0]).toEqual([null, null, '2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04', '2026-12-05']);
    expect(weeks.at(-1)).toEqual(['2026-12-27', '2026-12-28', '2026-12-29', '2026-12-30', '2026-12-31', null, null]);
    expect(weeks.every((week) => week.length === 7)).toBe(true);
    expect(weeksOf('2026-02').flat().filter(Boolean)).toHaveLength(28);
  });
});

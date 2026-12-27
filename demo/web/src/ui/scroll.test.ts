import { expect, it } from 'vitest';
import { shiftToShow } from './scroll';

/** 100~300 이 보이는 목록 */
const shift = (start: number, end: number) => shiftToShow(start, end, 100, 300, 20);

it('이미 다 보이면 그대로 둔다', () => expect([shift(100, 180), shift(220, 300)]).toEqual([0, 0]));
it('밖에 있으면 이웃이 조금 보이는 만큼만 옮긴다', () => expect([shift(40, 90), shift(290, 340)]).toEqual([-80, 60]));
it('목록보다 길면 앞부분을 보여 준다', () => expect(shift(250, 600)).toBe(130));
it('옮기고 나서 앞부분이 잘리지 않는다', () => expect(shift(150, 340)).toBe(50));

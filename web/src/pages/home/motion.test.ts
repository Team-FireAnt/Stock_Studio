import { expect, it } from 'vitest';
import { revealBy } from './motion';

const view = { top: 100, bottom: 800 };

it('다 보이면 움직이지 않고, 아래로 넘치면 넘친 만큼만 내린다', () => {
  expect(revealBy({ top: 200, bottom: 700 }, view)).toBe(0);
  expect(revealBy({ top: 600, bottom: 1_000 }, view)).toBe(200);
});
it('화면보다 크면 위쪽이 머리 줄에 가려지지 않는 데까지만 내린다', () => {
  expect(revealBy({ top: 300, bottom: 1_300 }, view)).toBe(200);
  expect(revealBy({ top: 40, bottom: 500 }, view)).toBe(-60);
});

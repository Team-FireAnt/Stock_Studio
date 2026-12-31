import { expect, it } from 'vitest';
import { firstTrail, here, moved, opened } from './trail';

it('처음에는 이 화면의 종목이 가운데다', () => {
  expect(here(firstTrail('000660'))).toBe('000660');
  expect(moved(firstTrail('000660'), -1).at).toBe(0);
  expect(moved(firstTrail('000660'), 1).at).toBe(0);
});

it('회사를 누르면 그 회사로 가고, 앞뒤로 오갈 수 있다', () => {
  const two = opened(opened(firstTrail('000660'), '095610'), '110990');
  expect(here(two)).toBe('110990');
  const back = moved(two, -1);
  expect(here(back)).toBe('095610');
  expect(here(moved(back, 1))).toBe('110990');
  expect(here(moved(moved(back, -1), -1))).toBe('000660');
});

it('뒤로 온 곳에서 다른 회사를 누르면 그 뒤에 본 것은 버린다', () => {
  const back = moved(opened(opened(firstTrail('000660'), '095610'), '110990'), -1);
  expect(opened(back, '042700').seen).toEqual(['000660', '095610', '042700']);
  expect(opened(back, '095610')).toBe(back);
});

import { expect, it } from 'vitest';
import { isMeant } from './useMeant';

it('두 번째 누름과, 목록이 움직인 직후의 누름은 다른 줄을 누르려던 것이다', () => {
  expect(isMeant(1, Infinity)).toBe(true); // 한 번도 움직이지 않았다
  expect(isMeant(2, Infinity)).toBe(false);
  expect(isMeant(3, 5_000)).toBe(false);
  expect(isMeant(1, 100)).toBe(false); // 천천히 두 번 누르면 횟수가 다시 1 이다
  expect(isMeant(1, -20)).toBe(false); // 화면이 바쁜 사이에 눌러서 움직인 뒤에야 받았다
  expect(isMeant(1, 700)).toBe(true);
});

it('글자판은 초점이 있는 버튼을 누르므로 언제나 받는다', () => {
  expect(isMeant(0, 0)).toBe(true);
});

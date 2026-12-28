import { describe, expect, it } from 'vitest';
import { join, step, type Target } from './edit';
import { MID, mid, wide, WIDE } from './sample';
import { namesOf, toldOf, whereIs } from './words';

it('이름이 넷부터는 줄여 부른다', () => {
  expect(namesOf(['chart', 'book', 'order'], WIDE.rules)).toBe('차트, 호가, 주문');
  expect(namesOf(['chart', 'book', 'order', 'news'], WIDE.rules)).toBe('차트 등 4개');
});

describe('놓을 곳', () => {
  it('판의 끝, 한 패널이나 여러 패널의 옆, 탭을 가려 말한다', () => {
    const where = (target: Target, name = 'news') => whereIs(name, target, wide.root, WIDE.rules);
    expect(where({ path: [], side: 'left' })).toBe('맨 왼쪽에');
    expect(where({ path: [0, 1, 0], side: 'above' })).toBe('호가 위에');
    expect(where({ path: [0, 0], side: 'right' })).toBe('차트, 체결 오른쪽에');
    expect(where({ path: [0, 2, 0], side: 'tab' })).toBe('주문 자리에 탭으로');
  });
  it('옮기는 패널 자신은 말하지 않는다', () => {
    expect(whereIs('book', { path: [0, 1], side: 'right' }, wide.root, WIDE.rules)).toBe('커뮤니티 오른쪽에');
  });
  it('빈 판에서는 끝을 가리지 않는다', () => {
    expect(whereIs('book', { path: [], side: 'right' }, { dir: 'column', parts: [] }, WIDE.rules)).toBe('여기에');
  });
});

it('화살표 키로 옮긴 결과를 말한다', () => {
  const { rules } = WIDE;
  expect(toldOf('chart', 'right', step(wide, WIDE, 'chart', 'right'), rules)).toBe('차트 패널을 호가 오른쪽에 놓았어요.');
  expect(toldOf('chart', 'left', step(wide, WIDE, 'chart', 'left'), rules)).toBe('차트 패널을 맨 왼쪽에 놓았어요.');
  expect(toldOf('order', 'left', step(mid, MID, 'order', 'left'), MID.rules)).toBe('주문 패널을 탭에서 꺼내 왼쪽에 놓았어요.');
  expect(toldOf('order', 'left', join(wide, WIDE, 'order', 'left'), rules)).toBe('주문 패널을 호가 자리에 탭으로 놓았어요.');
  expect(toldOf('order', 'above', null, rules)).toBe('위로는 더 옮길 수 없어요.');
});

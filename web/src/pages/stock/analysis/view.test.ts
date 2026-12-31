import { expect, it } from 'vitest';
import { readView, writeView, type View } from './view';

const again = (view: View) => readView(new URLSearchParams(writeView(view).toString()));

it('주소에 적은 것을 그대로 다시 읽는다', () => {
  const view = { see: 'word:반도체 제조장비' };
  expect(again(view)).toEqual(view);
});

it('고른 것이 없으면 주소에 적지 않는다', () => {
  expect(writeView({ see: null }).toString()).toBe('');
  expect(again({ see: null })).toEqual({ see: null });
});

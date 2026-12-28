import { expect, it } from 'vitest';
import { FIRST_RULE, readView, writeView, type View } from './view';

const again = (view: View) => readView(new URLSearchParams(writeView(view).toString()));

it('주소에 적은 것을 그대로 다시 읽는다', () => {
  const view = { see: 'theme:반도체 소재·부품', rule: { leader_pct: 2.5, follow_pct: 0.5, within_min: 15 }, swap: true };
  expect(again(view)).toEqual(view);
});

it('처음 값은 주소에 적지 않는다', () => {
  const view = { see: null, rule: FIRST_RULE, swap: false };
  expect(writeView(view).toString()).toBe('');
  expect(again(view)).toEqual(view);
});

it('읽을 수 없는 규칙은 처음 규칙으로 본다', () => {
  for (const rule of ['', '3-1', 'a-b-c', '0-1-30', '31-1-30', '3-1-0', '3-1-181', '3-1-2.5'])
    expect(readView(new URLSearchParams({ rule })).rule).toEqual(FIRST_RULE);
});

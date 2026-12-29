import { expect, it } from 'vitest';
import { kstEpoch } from '../format';
import { indicesOf } from './indices';

it('서버가 준 지수를 화면의 모양으로 바꾸고, 받지 못한 값은 비워 둔다', () => {
  const got = indicesOf({
    indices: [
      { name: 'KOSPI', value: 2650.12, change_pct: 0.42, time: '2026-12-28T10:15:00+09:00' },
      { name: 'KOSDAQ', value: 870.5, change_pct: -0.3, time: '2026-12-28T10:15:10+09:00' },
    ],
  });
  expect(got.items.map((i) => [i.market, i.name, i.level, i.change_pct])).toEqual([
    ['KOSPI', '코스피', 2650.12, 0.42],
    ['KOSDAQ', '코스닥', 870.5, -0.3],
  ]);
  expect(got.items[0]).toMatchObject({ up: null, flat: null, down: null, value: null, line: [] });
  expect(got.at).toBe(kstEpoch('2026-12-28', '10:15') + 10);
  expect(got.day).toBe('2026-12-28');
  expect(got.note).toBe('');
});

it('모르는 지수는 빼고, 하나도 없으면 시각을 모른다', () => {
  expect(indicesOf({ indices: [{ name: 'KRX100', value: 1, change_pct: 0, time: '2026-12-28T10:15:00+09:00' }] }).items).toEqual([]);
  expect(indicesOf({ indices: [] })).toEqual({ day: '', at: null, items: [], note: '' });
});

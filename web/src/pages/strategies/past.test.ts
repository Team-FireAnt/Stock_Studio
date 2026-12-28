import { expect, it } from 'vitest';
import type { RunRow } from '../../api/types';
import { pastOf } from './past';

const row = (id: number) => ({ id, started: id * 100, pnl: id }) as RunRow;
const ids = (rows: RunRow[], shown: number) => pastOf(rows, { id: shown, started: shown * 100 }).map((r) => r.id);

it('지금 보는 실행이 목록에 없으면 켠 차례에 맞는 자리에 넣는다', () => {
  expect(ids([row(9), row(7)], 7)).toEqual([9, 7]);
  expect(ids([row(9), row(7)], 12)).toEqual([12, 9, 7]); // 방금 켰는데 목록은 아직 옛것이다
  expect(ids([row(9), row(7)], 2)).toEqual([9, 7, 2]); // 최근 20개에 들지 않는 오래된 것이다
  expect(ids([], 3)).toEqual([3]);
});

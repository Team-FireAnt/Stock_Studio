import { expect, it } from 'vitest';
import { keepOrder } from './steady';

it('보던 순서를 지키면서 값만 바꾼다', () => {
  const shown = [{ id: 'a', v: 1 }, { id: 'b', v: 1 }, { id: 'gone', v: 1 }];
  const next = [{ id: 'new', v: 2 }, { id: 'b', v: 2 }, { id: 'a', v: 2 }];
  expect(keepOrder(shown, next, (x) => x.id)).toEqual([{ id: 'a', v: 2 }, { id: 'b', v: 2 }, { id: 'gone', v: 1 }]);
});

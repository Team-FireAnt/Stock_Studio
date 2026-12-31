import { expect, it } from 'vitest';
import { chartName, copyName, keepOrder, NAME_MAX } from './names';

it('사본과 가져온 차트는 이름으로 알아본다', () => {
  expect(copyName('따라 사기')).toBe('따라 사기 사본');
  expect(chartName('하이닉스 공급사 따라 사기')).toBe('하이닉스 공급사 따라 사기 차트');
  expect(chartName('거래량 급증 차트')).toBe('거래량 급증 차트');
});

it('긴 이름도 서버가 번호를 붙일 자리까지 두고 줄인다', () => {
  const long = '가'.repeat(NAME_MAX);
  for (const name of [copyName(long), chartName(long)]) expect(name.length).toBeLessThanOrEqual(NAME_MAX - 4);
});

it('저장해서 서버의 순서가 바뀌어도 보여 주던 순서를 지키고, 새 전략만 맨 위에 둔다', () => {
  const rows = [5, 1, 3, 4].map((id) => ({ id }));
  expect(keepOrder(rows, [3, 2, 1]).map((r) => r.id)).toEqual([5, 4, 3, 1]);
  expect(keepOrder(rows, []).map((r) => r.id)).toEqual([5, 1, 3, 4]);
});

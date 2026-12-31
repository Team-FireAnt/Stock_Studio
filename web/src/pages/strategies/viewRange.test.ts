import { expect, it, vi } from 'vitest';
import { joinSync } from '../../chart/sync';
import { SYNC, ViewRange } from './viewRange';

const chart = () => ({ onCrosshair: vi.fn(), onRange: vi.fn(), onAxis: vi.fn() });
const at = (t: number, count = 90) => ({ tf: '1m' as const, t, extra: 0, count });

it('차트들을 정한 구간으로 옮기고, 너비가 바뀌면 그 너비에 맞는 구간을 다시 고른다', () => {
  const [left, right] = [chart(), chart()];
  joinSync(SYNC, left);
  joinSync(SYNC, right);
  const range = new ViewRange();
  range.join();
  range.show((width) => at(600, width / 5), 400);
  for (const c of [left, right]) expect(c.onRange).toHaveBeenLastCalledWith(at(600, 80));
  range.fit(300);
  for (const c of [left, right]) expect(c.onRange).toHaveBeenLastCalledWith(at(600, 60));
});

it('사용자가 옮긴 구간은 너비가 바뀌어도 그대로 두고, 볼 순간이 없으면 건드리지 않는다', () => {
  const [left, right] = [chart(), chart()];
  joinSync(SYNC, left);
  const { group } = joinSync(SYNC, right);
  const range = new ViewRange();
  range.join();
  range.show(() => at(600), 400);
  group.range(right, at(300)); // 오른쪽 차트를 끌었다
  range.fit(300);
  for (const c of [left, right]) expect(c.onRange).toHaveBeenLastCalledWith(at(300));

  range.show(null, 300);
  left.onRange.mockClear();
  range.fit(500);
  expect(left.onRange).not.toHaveBeenCalled();
});

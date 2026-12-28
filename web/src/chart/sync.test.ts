import { describe, expect, it, vi } from 'vitest';
import { joinSync } from './sync';

const member = () => ({ onCrosshair: vi.fn(), onRange: vi.fn(), onAxis: vi.fn() });
const range = { tf: '1m' as const, t: 60, extra: 1.5, count: 100 };

describe('차트끼리 맞추기', () => {
  it('이름이 같은 다른 차트에만 알린다', () => {
    const [a, b, other] = [member(), member(), member()];
    const joined = joinSync('g', a);
    joinSync('g', b);
    joinSync('h', other);
    joined.group.crosshair(a, [120, 180]);
    joined.group.range(a, range);
    expect(b.onCrosshair).toHaveBeenCalledExactlyOnceWith([120, 180]);
    expect(b.onRange).toHaveBeenCalledExactlyOnceWith(range);
    for (const m of [a, other]) {
      expect(m.onCrosshair).not.toHaveBeenCalled();
      expect(m.onRange).not.toHaveBeenCalled();
    }
  });

  it('가격 축은 가장 넓은 차트에 맞추고, 그 차트가 나가면 다시 줄인다', () => {
    const [a, b] = [member(), member()];
    const one = joinSync('axis', a);
    const two = joinSync('axis', b);
    one.group.axisWidth(a, 60);
    two.group.axisWidth(b, 82);
    expect(a.onAxis).toHaveBeenLastCalledWith(82);
    const calls = a.onAxis.mock.calls.length;
    two.group.axisWidth(b, 82); // 그대로면 다시 알리지 않는다
    expect(a.onAxis).toHaveBeenCalledTimes(calls);
    two.leave();
    expect(a.onAxis).toHaveBeenLastCalledWith(60);
  });

  it('모두 나간 이름을 다시 쓰면 새로 시작한다', () => {
    const [a, b] = [member(), member()];
    const first = joinSync('again', a);
    first.leave();
    const second = joinSync('again', b);
    expect(second.group).not.toBe(first.group);
    second.group.crosshair(b, null);
    expect(a.onCrosshair).not.toHaveBeenCalled();
  });
});

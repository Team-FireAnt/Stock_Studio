import { describe, expect, it } from 'vitest';
import type { TradeTick } from '../api/types';
import { joinTicks, tickKeys } from './ticks';

const tick = (t: number, volume = 1, more: Partial<TradeTick> = {}): TradeTick =>
  ({ t, volume, price: 100, side: 'buy', change_pct: 0, ...more });

describe('줄 이름', () => {
  it('똑같은 체결끼리도 이름이 다르고, 새 체결이 붙어도 있던 줄의 이름은 바뀌지 않는다', () => {
    const before = [tick(2), tick(1), tick(1)];
    const keys = tickKeys(before);
    expect(new Set(keys).size).toBe(3);
    expect(tickKeys([tick(2), ...before]).slice(1)).toEqual(keys);
  });
  it('가격이나 방향이 다르면 다른 체결이다', () => {
    const [a, b, c] = tickKeys([tick(1), tick(1, 1, { price: 101 }), tick(1, 1, { side: 'sell' })]);
    expect([a, b, c].map((k) => k!.endsWith(' 0'))).toEqual([true, true, true]);
    expect(new Set([a, b, c]).size).toBe(3);
  });
});

describe('REST 와 실시간 합치기', () => {
  const volumes = (list: TradeTick[]) => list.map((x) => x.volume);

  it('양쪽에 다 있는 체결은 한 번만 나온다', () => {
    const read = [tick(3, 30), tick(2, 20), tick(1, 10)];
    expect(volumes(joinTicks(read, [tick(4, 40), tick(3, 30)], 10))).toEqual([40, 30, 20, 10]);
  });
  it('같은 초의 똑같은 체결이 두 번 있었으면 두 줄이다', () => {
    expect(volumes(joinTicks([tick(1, 7), tick(1, 7)], [tick(1, 7)], 10))).toEqual([7, 7]);
    expect(volumes(joinTicks([tick(1, 7)], [tick(1, 7), tick(1, 7)], 10))).toEqual([7, 7]);
  });
  it('늦게 도착한 옛 체결은 제 시각에 들어가고, 정한 수만 남긴다', () => {
    const joined = joinTicks([tick(5, 50), tick(3, 30)], [tick(6, 60), tick(4, 40)], 3);
    expect(volumes(joined)).toEqual([60, 50, 40]);
  });
  it('같은 초에서는 실시간으로 받은 것이 위에 온다', () => {
    expect(volumes(joinTicks([tick(5, 1), tick(5, 2)], [tick(5, 3)], 10))).toEqual([3, 1, 2]);
  });
});

import type { TradeTick } from '../api/types';

/** 체결에는 번호가 없다. 이것이 같으면 겉으로는 구별할 수 없는 체결이다 */
const nameOf = (tick: TradeTick) => `${tick.t} ${tick.price} ${tick.volume} ${tick.side}`;

/**
 * 줄마다 붙이는 이름. 똑같은 체결이 여럿이면 오래된 것부터 번호를 매겨서, 위에 새 체결이 붙어도 있던 줄의 이름은 그대로다.
 * ticks 는 최신부터다.
 */
export function tickKeys(ticks: readonly TradeTick[]): string[] {
  const seen = new Map<string, number>();
  return ticks.toReversed().map((tick) => {
    const name = nameOf(tick);
    const n = seen.get(name) ?? 0;
    seen.set(name, n + 1);
    return `${name} ${n}`;
  }).reverse();
}

/**
 * REST 로 읽은 체결과 실시간으로 받은 체결을 합친다. 둘 다 최신부터고, 같은 때를 겹쳐 담고 있을 수 있다.
 * 같은 체결이 양쪽에 있으면 한 번만 센다. 1초 안에 똑같은 체결이 정말 여러 번 있었으면 많은 쪽의 수를 따른다.
 */
export function joinTicks(read: readonly TradeTick[], heard: readonly TradeTick[], limit: number): TradeTick[] {
  const both = new Map<string, number>();
  for (const tick of heard) both.set(nameOf(tick), (both.get(nameOf(tick)) ?? 0) + 1);
  const rest = read.filter((tick) => {
    const left = both.get(nameOf(tick)) ?? 0;
    if (left > 0) both.set(nameOf(tick), left - 1);
    return left === 0;
  });
  // 늦게 도착한 체결도 제 시각에 놓는다. 같은 초에서는 실시간으로 받은 것이 나중 것이다
  return [...heard, ...rest].sort((a, b) => b.t - a.t).slice(0, limit);
}

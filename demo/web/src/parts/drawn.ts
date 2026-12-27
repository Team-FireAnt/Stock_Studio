import type { Drawings, Order } from '../api/types';

/** 차트에 그려진 모양 그대로. line 선, level 가로 점선, band 칠한 구간, dot 봉 위의 점, buy·sell 사고판 자리 */
export type Shape = 'line' | 'level' | 'band' | 'dot' | 'buy' | 'sell';

/** 전략 코드가 차트 하나에 남긴 것 하나 */
export interface Drawn {
  id: string;
  shape: Shape;
  name: string;
  /** 코드에 적은 색 이름. --c-… 로 칠한다. 사고판 자리는 색이 없다 */
  color: string | null;
  /** 코드의 줄 번호. 파는 까닭이 여럿이면 줄도 여럿이다 */
  lines: number[];
  /** 구간, 점, 체결이 나온 횟수. 선은 세지 않는다 */
  times: number | null;
}

type Source = { id: string; name: string; color: string; line: number };

/** 이 종목의 차트에 코드가 그린 것. 코드에 적힌 순서다 */
export function drawnOn({ plots, hlines, highlights, marks }: Drawings, symbol: string): Drawn[] {
  const pick = (shape: Shape, times: number | null, { id, name, color, line }: Source): Drawn => ({
    id, shape, name, color, lines: [line], times,
  });
  return [
    ...plots.filter((p) => p.symbol === symbol).map((p) => pick('line', null, p)),
    ...hlines.filter((h) => h.symbols.includes(symbol)).map((h) => pick('level', null, h)),
    ...highlights.filter((h) => h.symbol === symbol).map((h) => pick('band', h.ranges.length, h)),
    ...marks.filter((m) => m.symbol === symbol).map((m) => pick('dot', m.times.length, m)),
  ].sort((a, b) => a.lines[0]! - b.lines[0]!);
}

/** 이 종목을 사고판 자리. 체결된 주문만 센다 */
export function dealtOn(orders: readonly Order[], symbol: string): Drawn[] {
  const filled = orders.filter((o) => o.symbol === symbol && o.filled > 0);
  return ([['buy', '매수'], ['sell', '매도']] as const).flatMap(([side, name]) => {
    const own = filled.filter((o) => o.side === side);
    const lines = [...new Set(own.flatMap((o) => o.line ?? []))].sort((a, b) => a - b);
    return own.length ? [{ id: side, shape: side, name, color: null, lines, times: own.length }] : [];
  });
}

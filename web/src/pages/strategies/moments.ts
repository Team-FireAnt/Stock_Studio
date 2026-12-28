import type { Epoch, Order, Preview, Timeframe } from '../../api/types';
import type { SharedRange } from '../../chart/sync';
import { isMinutes, TF_SECONDS } from '../../chart/time';

/** 차트에서 차례로 넘겨 볼 순간 하나 */
export interface Moment {
  t: Epoch;
  symbol: string;
  /** "매수", "trigger" */
  name: string;
  /** 코드의 줄. 모르면 null */
  line: number | null;
}

const filledAt = (o: Order) => o.fills[0]?.t ?? o.t;

/** 사고판 순간들. 매매가 없는 코드면 표시와 칠한 구간이 시작된 순간들이다. 오래된 것부터 */
export function momentsOf({ orders, drawings }: Pick<Preview, 'orders' | 'drawings'>): Moment[] {
  const deals = orders
    .filter((o) => o.filled > 0)
    .map((o): Moment => ({ t: filledAt(o), symbol: o.symbol, name: o.side === 'buy' ? '매수' : '매도', line: o.line }));
  const at = ({ symbol, name, line }: Omit<Moment, 't'>) => (t: Epoch): Moment => ({ t, symbol, name, line });
  const drawn = [
    ...drawings.marks.flatMap((m) => m.times.map(at(m))),
    ...drawings.highlights.flatMap((h) => h.ranges.map(([from]) => from).map(at(h))),
  ];
  return (deals.length ? deals : drawn).sort((a, b) => a.t - b.t);
}

/** 전략은 분봉으로 판단하므로 전략의 차트도 분봉이다 */
const secondsOf = (tf: Timeframe) => (isMinutes(tf) ? TF_SECONDS[tf] : 86_400);
/** 가격 축을 뺀 너비에 봉이 이만큼(px) 떨어져 있어야 봉의 몸통이 보인다 */
const SPACING = 4.6;
const AXIS = 72;
/** 그 너비의 차트에 알아볼 수 있게 들어가는 봉 수 */
export const roomOf = (width: number): number => Math.min(150, Math.max(50, Math.floor((width - AXIS) / SPACING)));

/** 순간의 앞과 끝에 두는 봉 수 */
const BEFORE = 20;
const END = 6;

/** 그 순간이 보이는 구간. 얼마 지나지 않았으면 지금까지 이어서, 오래전이면 그 앞뒤를 보여 준다. room 은 차트에 들어가는 봉 수다 */
export function rangeAt(t: Epoch, tf: Timeframe, now: Epoch, room: number): SharedRange {
  const since = Math.ceil((now - t) / secondsOf(tf));
  const all = BEFORE + since + END;
  if (all <= room) return { tf, t: now, extra: END, count: Math.max(all, Math.min(80, room)) };
  return { tf, t: t + Math.round(room * 0.6) * secondsOf(tf), extra: 0, count: room };
}

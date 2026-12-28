import type { DailyRow, Epoch, Flow, Quote } from '../../api/types';
import { kst } from '../../format';

export interface Band {
  /** 이 줄이 담은 가격. 한 가격이면 둘이 같다 */
  low: number;
  high: number;
  buy: number;
  sell: number;
}

/** 가격이 너무 여러 개면 이웃한 가격끼리 묶어 most 줄 안쪽으로 줄인다. 비싼 가격부터다 */
export function bands(rows: Flow['by_price'], most: number): Band[] {
  const each = Math.max(1, Math.ceil(rows.length / most));
  const out: Band[] = [];
  for (let i = 0; i < rows.length; i += each) {
    const some = rows.slice(i, i + each);
    out.push({
      high: some[0]!.price, low: some.at(-1)!.price,
      buy: some.reduce((n, r) => n + r.buy, 0), sell: some.reduce((n, r) => n + r.sell, 0),
    });
  }
  return out;
}

/** 이 시간이 지나야 체결강도의 축을 정하는 데 쓴다(초) */
const SETTLE = 10 * 60;

/**
 * 체결강도 차트의 위아래 끝. 9시 직후에는 체결이 몇 건뿐이라 값이 수백 %까지 튀는데, 거기에 맞추면 하루의 움직임이 납작해진다.
 * 그래서 처음 10분은 빼고 정한다. 그동안의 선은 위에서 잘린다.
 */
export function strengthRange(points: readonly [Epoch, number][]): [number, number] {
  const first = points[0]?.[0] ?? 0;
  const later = points.filter(([t]) => t >= first + SETTLE);
  const values = [100, ...(later.length ? later : points).map(([, v]) => v)];
  const low = Math.min(...values);
  const high = Math.max(...values);
  const room = Math.max(10, (high - low) * 0.12);
  return [Math.max(0, low - room), high + room];
}

/** 축에 적을 값. 너무 촘촘하지 않게 고르고, 100% 는 따로 그리므로 뺀다 */
export function strengthTicks(low: number, high: number): number[] {
  const step = [5, 10, 25, 50, 100, 250, 500].find((s) => (high - low) / s <= 4) ?? 1_000;
  const out: number[] = [];
  for (let v = Math.ceil(low / step) * step; v <= high; v += step) {
    if (Math.abs(v - 100) > (high - low) / 10) out.push(v);
  }
  return out;
}

/** 지금 시세가 이 날의 것인지. 오늘 정규장 체결이 아직 없으면 아니다 */
const isLive = (day: string, now: Quote) => now.t !== null && kst(now.t).day === day;

/** 일별 표에서 오늘 줄을 지금 시세로 바꾼다. 표는 가끔만 다시 읽어서 그대로 두면 위의 현재가와 어긋난다 */
export function liveDaily(rows: readonly DailyRow[], now: Quote): readonly DailyRow[] {
  const { t, price, open, high, low, change_pct, volume, value } = now;
  if (t === null || price === null || open === null || high === null || low === null) return rows;
  const { day } = kst(t);
  return rows.map((row) => (row.day === day ? { day, close: price, open, high, low, change_pct, volume, value } : row));
}

/** 그날의 마지막 가격. 오늘이면 지금 가격이다 */
export const closeOf = ({ day, daily }: Flow, now: Quote) => liveDaily(daily, now).find((d) => d.day === day)?.close ?? null;

/** 그날 끝까지의 체결강도. 오늘이면 지금의 값이다 */
export const strengthOf = ({ day, strength }: Flow, now: Quote) =>
  isLive(day, now) ? now.strength : (strength.at(-1)?.[1] ?? null);

/** 부분이 전체에서 차지하는 비율(%). 전체가 0 이면 0 */
export const portion = (part: number, whole: number) => (whole > 0 ? (part / whole) * 100 : 0);

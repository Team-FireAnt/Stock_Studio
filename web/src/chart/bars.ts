import type { BarTuple, Epoch, PeriodFrame, Timeframe } from '../api/types';
import { barEnd, dayOf, dayOpen, isMinutes, isPeriod, isRegular, KRX_OPEN, minuteOf, periodOf, periodStart } from './time';

/** BarTuple 의 자리 이름. bar[CLOSE] 처럼 쓴다. */
export const TIME = 0;
export const OPEN = 1;
export const HIGH = 2;
export const LOW = 3;
export const CLOSE = 4;
export const VOLUME = 5;
export const VALUE = 6;
/** 봉이 끝나는 시각. 서버가 주지 않은 봉에는 없으므로 endOf 로 읽는다 */
export const END = 7;

export type Bars = readonly BarTuple[];

/** 봉마다 값 하나씩만 뽑는다. 실시간으로 봉이 바뀔 때마다 부르므로, 2만 개에서 30배쯤 느린 Float64Array.from 대신 직접 돈다. */
export function column(bars: Bars, field: 1 | 2 | 3 | 4 | 5 | 6): Float64Array {
  const out = new Float64Array(bars.length);
  for (let i = 0; i < out.length; i++) out[i] = bars[i]![field];
  return out;
}

/** 봉이 끝나는 시각. 서버가 준 것이 있으면 그것이고, 없으면 시작 시각과 봉의 길이로 계산한다 */
export const endOf = (bar: BarTuple, tf: Timeframe): Epoch => bar[END] ?? barEnd(bar[TIME], tf);

/** 화면에 적는 봉의 시각. 분봉은 끝나는 시각을 적고(09:01~09:02 의 봉은 "09:02"), 틱과 일봉부터는 시작 시각을 적는다 */
export const shownTime = (bar: BarTuple, tf: Timeframe): Epoch => (isMinutes(tf) ? endOf(bar, tf) : bar[TIME]);

/** t 와 같거나 앞선 마지막 봉의 번호. 없으면 -1 */
export function lastAtOrBefore(bars: Bars, t: Epoch): number {
  let lo = 0;
  let hi = bars.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (bars[mid]![TIME] <= t) lo = mid + 1;
    else hi = mid;
  }
  return lo - 1;
}

/** t 보다 먼저 시작한 봉의 수. 틱의 시각은 만분의 1초까지 있다 */
export const countBefore = (bars: Bars, t: Epoch) => lastAtOrBefore(bars, t - 0.000_05) + 1;

/** time 이 속한 봉의 번호. 봉 사이의 빈 시간이면 -1. 일봉부터는 날짜만 보므로 장 시작 전과 장 마감 뒤도 그날의 봉에 속한다 */
export function barAt(bars: Bars, tf: Timeframe, time: Epoch): number {
  const t = isPeriod(tf) ? dayOpen(time) : time;
  const i = lastAtOrBefore(bars, t);
  return i >= 0 && t < endOf(bars[i]!, tf) ? i : -1;
}

/**
 * 다른 차트가 [start, end) 를 가리킬 때 함께 가리킬 봉의 번호. 그때의 봉이 없으면 -1
 * 주봉의 월요일이 휴일이면 그 주의 첫 일봉이고, 체결이 없던 초이면 바로 앞의 체결이다.
 */
export function barDuring(bars: Bars, tf: Timeframe, start: Epoch, end: Epoch): number {
  const inside = barAt(bars, tf, start);
  if (inside >= 0) return inside;
  const before = lastAtOrBefore(bars, start);
  const next = bars[before + 1];
  if (next && next[TIME] < end) return before + 1;
  return tf === 'tick' && before >= 0 && dayOf(bars[before]![TIME]) === dayOf(start) ? before : -1;
}

/** at 까지 끝난 봉의 수 */
export function closedCount(bars: Bars, tf: Timeframe, at: Epoch): number {
  let n = lastAtOrBefore(bars, at) + 1;
  while (n > 0 && endOf(bars[n - 1]!, tf) > at) n--;
  return n;
}

/** 봉의 방향. 시가와 종가가 같으면 앞 봉의 종가와 견준다. 오름 1, 내림 -1, 그대로 0 */
export function barDirection(bars: Bars, i: number): -1 | 0 | 1 {
  const bar = bars[i]!;
  const from = bar[CLOSE] === bar[OPEN] ? (bars[i - 1]?.[CLOSE] ?? bar[OPEN]) : bar[OPEN];
  return bar[CLOSE] > from ? 1 : bar[CLOSE] < from ? -1 : 0;
}

/**
 * 봉마다 견줄 앞의 종가. 분봉과 틱은 그날의 전일 종가이고, 일봉부터는 바로 앞 봉의 종가다. 모르면 NaN.
 * 마지막 날은 서버가 준 값을 쓰고, 그 앞은 바로 앞 거래일의 마지막 정규장 봉에서 읽는다.
 */
export function previousCloses(bars: Bars, days: readonly number[], prevClose: number | null): Float64Array {
  const out = new Float64Array(bars.length).fill(NaN);
  let known = NaN;
  for (let d = 0; d < days.length; d++) {
    const start = days[d]!;
    const end = days[d + 1] ?? bars.length;
    out.fill(d === days.length - 1 && prevClose !== null ? prevClose : known, start, end);
    let last = end - 1;
    while (last >= start && !isRegular(bars[last]![TIME])) last--; // 시간외 체결은 종가가 아니다
    known = last < start ? NaN : bars[last]![CLOSE];
  }
  return out;
}

/** 그날의 첫 봉부터 있는지. 앞이 잘린 날은 하루 누적값(VWAP)을 계산할 수 없다. 틱은 09:00 의 체결도 그 앞이 잘렸을 수 있어 믿지 않는다. */
export const startsAtOpen = (bars: Bars, tf: Timeframe) =>
  bars.length > 0 && tf !== 'tick' && (tf === '1d' || minuteOf(bars[0]![TIME]) <= KRX_OPEN);

// ---- 합치기 -----------------------------------------------------------------

/** 실시간으로 받은 봉 하나를 넣는다. 같은 시각의 봉이 있으면 바꾸고, 바뀐 것이 없으면 받은 배열을 그대로 돌려준다. */
export function mergeBar(bars: BarTuple[], bar: BarTuple): BarTuple[] {
  const i = lastAtOrBefore(bars, bar[TIME]);
  if (i < 0 || bars[i]![TIME] !== bar[TIME]) return [...bars.slice(0, i + 1), bar, ...bars.slice(i + 1)];
  if (!isNewer(bar, bars[i]!)) return bars;
  const next = bars.slice();
  next[i] = bar;
  return next;
}

/** 서버에서 다시 읽은 구간(fresh)을 갖고 있던 봉에 합친다. */
export function mergePage(bars: BarTuple[], fresh: BarTuple[]): BarTuple[] {
  if (!bars.length) return fresh;
  const out: BarTuple[] = [];
  let a = 0;
  let b = 0;
  while (a < bars.length || b < fresh.length) {
    const x = bars[a];
    const y = fresh[b];
    if (!y || (x && x[TIME] < y[TIME])) {
      out.push(x!);
      a++;
    } else if (!x || y[TIME] < x[TIME]) {
      out.push(y);
      b++;
    } else {
      out.push(isNewer(y, x) ? y : x);
      a++;
      b++;
    }
  }
  return out;
}

/** 이번 주, 달, 해의 봉. rest 는 지금 보여 주는 날을 뺀 나머지이고, 그날이 기간의 첫 거래일이면 없다. */
export function withDay(rest: BarTuple | null, day: BarTuple, tf: PeriodFrame): BarTuple {
  const [, open, high, low, close, volume, value] = day;
  if (!rest) return [periodStart(periodOf(day[TIME], tf), tf), open, high, low, close, volume, value];
  return [rest[TIME], rest[OPEN], Math.max(rest[HIGH], high), Math.min(rest[LOW], low), close, rest[VOLUME] + volume, rest[VALUE] + value];
}

/** 봉의 거래량은 늘기만 하므로 거래량이 큰 쪽이 나중 것이다. 순서가 뒤바뀌어 도착해도 옛 값으로 되돌아가지 않는다. */
const isNewer = (a: BarTuple, b: BarTuple) => a[VOLUME] > b[VOLUME] || (a[VOLUME] === b[VOLUME] && a.some((v, k) => v !== b[k]));

/** 두 봉이 같은 한국 날짜에 있는지 */
export const sameDay = (a: BarTuple, b: BarTuple) => dayOf(a[TIME]) === dayOf(b[TIME]);

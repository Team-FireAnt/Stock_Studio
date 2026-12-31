import type { Timeframe } from '../api/types';
import type { Bars } from './bars';
import { startsAtOpen, VALUE, VOLUME } from './bars';
import { spansDays } from './time';

/**
 * 지표 계산. 차트는 지표를 브라우저의 VM 으로 계산하고(studyCode.ts, #139), 여기 것은 VM 에 없는 계산(표준편차, vwap)과
 * VM 을 쓸 수 없을 때에 쓴다. sma, ema, rsi 의 정의는 언어의 것과 같다. 그래야 어느 쪽으로 계산해도 선이 겹친다.
 * 결과는 봉마다 하나이고, 이력이 모자라 계산할 수 없는 봉은 NaN 이다.
 */
type Values = ArrayLike<number>;

const blank = (n: number) => new Float64Array(n).fill(NaN);

/** 최근 n봉의 평균 */
export function sma(x: Values, n: number): Float64Array {
  const out = blank(x.length);
  let sum = 0;
  for (let i = 0; i < x.length; i++) {
    sum += x[i]!;
    if (i >= n) sum -= x[i - n]!;
    if (i >= n - 1) out[i] = sum / n;
  }
  return out;
}

/** 지수이동평균. 처음 n개의 평균에서 시작하고 새 값의 가중치는 2/(n+1) 이다. 앞쪽의 NaN 은 건너뛴다. */
export function ema(x: Values, n: number): Float64Array {
  return smooth(x, n, 2 / (n + 1));
}

function smooth(x: Values, n: number, weight: number): Float64Array {
  const out = blank(x.length);
  let first = 0;
  while (first < x.length && Number.isNaN(x[first]!)) first++;
  if (first + n > x.length) return out;
  let value = 0;
  for (let i = first; i < first + n; i++) value += x[i]! / n;
  out[first + n - 1] = value;
  for (let i = first + n; i < x.length; i++) out[i] = value += (x[i]! - value) * weight;
  return out;
}

/** 최근 n봉의 모집단 표준편차 */
export function stdev(x: Values, n: number): Float64Array {
  const out = blank(x.length);
  const mean = sma(x, n);
  for (let i = n - 1; i < x.length; i++) {
    let sum = 0;
    for (let k = i - n + 1; k <= i; k++) sum += (x[k]! - mean[i]!) ** 2;
    out[i] = Math.sqrt(sum / n);
  }
  return out;
}

/** 가운데 선(n봉 평균)을 이미 계산해 두었으면 middle 로 준다. 폭은 언제나 여기서 계산한다 */
export function bollinger(x: Values, n: number, width: number, middle: Float64Array = sma(x, n)): { upper: Float64Array; middle: Float64Array; lower: Float64Array } {
  const spread = stdev(x, n);
  return { upper: middle.map((m, i) => m + width * spread[i]!), middle, lower: middle.map((m, i) => m - width * spread[i]!) };
}

/** Wilder 방식 RSI. 처음 n개의 변화를 평균한 값에서 시작한다. 가격이 한 번도 움직이지 않았으면 50 이다. */
export function rsi(x: Values, n: number): Float64Array {
  const up = blank(x.length);
  const down = blank(x.length);
  for (let i = 1; i < x.length; i++) {
    up[i] = Math.max(x[i]! - x[i - 1]!, 0);
    down[i] = Math.max(x[i - 1]! - x[i]!, 0);
  }
  const gain = smooth(up, n, 1 / n);
  const loss = smooth(down, n, 1 / n);
  return gain.map((g, i) => (g + loss[i]! === 0 ? 50 : (100 * g) / (g + loss[i]!)));
}

export function macd(x: Values, fast: number, slow: number, signal: number): { line: Float64Array; signal: Float64Array; gap: Float64Array } {
  const slowLine = ema(x, slow);
  const line = ema(x, fast).map((v, i) => v - slowLine[i]!);
  const trigger = ema(line, signal);
  return { line, signal: trigger, gap: line.map((v, i) => v - trigger[i]!) };
}

/** 하루 동안의 거래량가중평균 가격. 날마다 새로 시작하므로 여러 날을 묶은 봉에는 없다. */
export function vwap(bars: Bars, days: readonly number[], tf: Timeframe): Float64Array {
  const out = blank(bars.length);
  if (spansDays(tf)) return out;
  for (let d = startsAtOpen(bars, tf) ? 0 : 1; d < days.length; d++) {
    let value = 0;
    let volume = 0;
    for (let i = days[d]!; i < (days[d + 1] ?? bars.length); i++) {
      value += bars[i]![VALUE];
      volume += bars[i]![VOLUME];
      if (volume > 0) out[i] = value / volume;
    }
  }
  return out;
}

import type { Coverage, Epoch, Pipeline } from '../../api/types';
import { niceStep } from '../../chart/scale';
import { kstEpoch } from '../../format';

export type Minute = Pipeline['minutes'][number];

/** 한 분. 체결이 하나도 없던 분은 건수가 0 이고 지연은 모른다(null) */
export interface Spot {
  t: Epoch;
  trades: number;
  peak: number;
  median: number | null;
  slow: number | null;
}

/** 서버는 체결이 있던 분만 준다. 처음부터 끝까지 빈 분을 채워 넣어 시간이 고르게 흐르게 한다 */
export function everyMinute(minutes: readonly Minute[]): Spot[] {
  const out: Spot[] = [];
  for (const m of minutes) {
    const last = out.at(-1);
    for (let t = (last?.t ?? m.t) + 60; t < m.t; t += 60) out.push({ t, trades: 0, peak: 0, median: null, slow: null });
    out.push({ t: m.t, trades: m.trades, peak: m.peak_per_s, median: m.delay_p50, slow: m.delay_p99 });
  }
  return out;
}

/** 기록은 길게는 40초 전에 읽은 것이다(화면 20초, 서버 20초). 그래서 끝난 지 이만큼(초) 지난 분까지만 센다 */
const SETTLING = 60;
/** 오늘을 볼 때 이 시각부터는 건수가 덜 찼을 수 있는 분이다 */
const settledUntil = (now: Epoch) => Math.floor((now - SETTLING) / 60) * 60;

/** 아직 다 모이지 않은 분을 뺀다. 그대로 그리면 체결이 갑자기 준 것처럼 보인다 */
export const settled = (minutes: readonly Minute[], now: Epoch) => minutes.filter((m) => m.t < settledUntil(now));

export interface Gap {
  from: Epoch;
  /** 이 시각 바로 앞까지 비어 있다 */
  to: Epoch;
}

/**
 * 정규장(09:00~15:20)에 체결이 하나도 들어오지 않은 시간. 여러 종목을 함께 모으므로 1분이 통째로 비는 일은 없어야 한다.
 * 15:20 부터는 동시호가라 체결이 없는 것이 맞다. now 는 오늘을 볼 때 아직 오지 않은 시간을 빼려고 받는다.
 */
export function gapsIn(minutes: readonly Minute[], day: string, now: Epoch): Gap[] {
  const seen = new Set(minutes.map((m) => m.t));
  const end = Math.min(kstEpoch(day, '15:20'), settledUntil(now));
  const gaps: Gap[] = [];
  for (let t = kstEpoch(day, '09:00'); t < end; t += 60) {
    if (seen.has(t)) continue;
    const last = gaps.at(-1);
    if (last?.to === t) last.to = t + 60;
    else gaps.push({ from: t, to: t + 60 });
  }
  return gaps;
}

/** 거래가 없는 것이 맞는 시간: 장 시작 전 거래가 끝난 뒤, 종가 동시호가, 장 마감 뒤 거래가 열리기 전 */
const QUIET = [['08:50', '09:00'], ['15:20', '15:30'], ['15:31', '15:40']] as const;

/** 파일에 봉이 없는 시간. 원래 거래가 없는 시간은 뺀다 */
export const holesIn = ({ gaps }: Pick<Coverage, 'gaps'>, day: string): Gap[] =>
  gaps
    .filter(([from, to]) => !QUIET.some(([start, end]) => from >= kstEpoch(day, start) && to <= kstEpoch(day, end)))
    .map(([from, to]) => ({ from, to }));

export const minutesIn = (gaps: readonly Gap[]) => gaps.reduce((sum, g) => sum + (g.to - g.from) / 60, 0);

/** 하루 동안 보통 걸린 시간(초). 분마다의 중간값을 그 분의 체결 수만큼 무겁게 쳐서 평균한다 */
export function usualDelay(minutes: readonly Minute[]): number | null {
  const trades = minutes.reduce((sum, m) => sum + m.trades, 0);
  return trades ? minutes.reduce((sum, m) => sum + m.delay_p50 * m.trades, 0) / trades : null;
}

/** 느린 1%가 걸린 시간(초)의 하루 중간값. 체결이 100건이 안 되는 분은 늦은 하나가 그 분의 느린 1%가 되므로 평균은 쓰지 않는다 */
export function usualSlow(minutes: readonly Minute[]): number | null {
  const slow = minutes.map((m) => m.delay_p99).sort((a, b) => a - b);
  return slow[Math.floor(slow.length / 2)] ?? null;
}

/** 1초에 가장 많이 온 분 */
export const busiest = (minutes: readonly Minute[]): Minute | null =>
  minutes.reduce<Minute | null>((top, m) => (!top || m.peak_per_s > top.peak_per_s ? m : top), null);

/** 0 부터 most 까지 담는 축의 맨 위와 눈금 간격. 맨 위를 눈금에 맞춘다 */
export function axisTo(most: number, lines: number): { top: number; step: number } {
  const step = niceStep(most, lines);
  return { top: Math.ceil(most / step - 1e-9) * step, step };
}

/**
 * 지연 그래프의 맨 위(초). 몇십 초 늦은 체결 하나에 맞추면 나머지가 바닥에 붙어 보이지 않으므로, 느린 쪽의 보통 값에
 * 맞추고 넘는 값은 위로 뺀다. least 는 언제나 보여야 하는 기준선이다.
 */
export function delayTop(minutes: readonly Minute[], least: number): number {
  return Math.max(least * 1.5, (usualSlow(minutes) ?? 0) * 2, ...minutes.map((m) => m.delay_p50 * 1.1));
}

const UNITS = ['B', 'KB', 'MB', 'GB', 'TB'];
/** 파일 크기. 79012737 → "79.0MB" */
export function bytes(v: number): string {
  let at = 0;
  let left = v;
  while (left >= 1_000 && at < UNITS.length - 1) {
    left /= 1_000;
    at += 1;
  }
  return `${at === 0 || left >= 100 ? Math.round(left) : left.toFixed(1)}${UNITS[at]}`;
}

import { epochOf, isoKst, marketGet } from './market';
import type { BarTuple, Candles, Epoch, MinuteFrame } from './types';

/**
 * 시세 서버의 봉(#57)과 지난 봉(#88 의 1번)을 화면의 봉으로 바꾼다.
 * 화면은 봉이 시작한 시각으로 자리를 잡고, 끝난 시각은 봉의 여덟째 칸에 담아 둔다.
 */

/** 분봉 하나(#57). 시각은 "2026-12-24T09:01:00+09:00" 처럼 적혀 있다 */
export interface TeamCandle {
  code: string;
  /** 봉이 시작한 시각 */
  time: string;
  /** 봉이 끝난 시각 */
  bar_close_time: string;
  session: 'pre' | 'regular' | 'after' | null;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  traded_value: number;
  prev_close: number | null;
}

/** 서버가 주는 봉의 길이 */
export type TeamInterval = '1m' | '5m' | '15m' | '30m' | '1h' | '1d';

/** 화면의 봉 길이를 서버의 것으로. 서버에 없는 길이는 null */
export const intervalOf = (tf: MinuteFrame | '1d'): TeamInterval | null =>
  tf === '60m' ? '1h' : (['1m', '5m', '15m', '30m', '1d'] as const).find((i) => i === tf) ?? null;

/** 지난 봉의 답. 봉은 오래된 것부터다 */
export interface TeamCandlePage {
  candles: TeamCandle[];
  /** 더 오래된 봉이 있는지 */
  more: boolean;
}

/** 한 번에 받는 봉의 수. 서버는 1,000개까지 준다 */
export const PAGE = 600;

/** 분봉 하나를 화면의 봉으로. 여덟째 칸에 끝난 시각을 담는다 */
export const barOf = (c: TeamCandle): BarTuple =>
  [epochOf(c.time), c.open, c.high, c.low, c.close, c.volume, c.traded_value, epochOf(c.bar_close_time)];

/** 지난 봉의 답을 화면의 봉 묶음으로. 전일 종가는 마지막 봉의 것이다 */
export const candlesOf = (page: TeamCandlePage, code: string, tf: MinuteFrame): Candles => ({
  symbol: code, tf, prev_close: page.candles.at(-1)?.prev_close ?? null, bars: page.candles.map(barOf), more: page.more, base: null,
});

/**
 * before 보다 먼저 시작한 끝난 봉을 count 개까지 읽는다. before 를 빼면 지금까지다.
 * 5분봉부터 1시간봉까지는 처음 물을 때 4~8초가 걸리므로, 부르는 쪽이 불러오는 중임을 보여 줘야 한다.
 */
export const fetchCandles = (
  { code, interval, before, count = PAGE }: { code: string; interval: TeamInterval; before?: Epoch; count?: number },
  signal?: AbortSignal,
) => marketGet<TeamCandlePage>('/candles', { code, interval, before: before === undefined ? undefined : isoKst(before), count }, signal);

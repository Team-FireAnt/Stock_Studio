import type { MinuteFrame, Timeframe } from '../api/types';
import { MINUTES } from '../chart/time';
import { createSavedStore } from '../state/store';

/** 차트를 처음 열었을 때의 봉 */
export const FIRST_FRAME = '5m';

/** 단위로 '분'을 고르면 보여 줄 봉. 이 브라우저에서 마지막으로 고른 분봉이다 */
export const lastMinutes = createSavedStore<MinuteFrame>('stock-studio.minutes', FIRST_FRAME, (v): v is MinuteFrame => MINUTES.some((tf) => tf === v));

const FRAMES: readonly Timeframe[] = ['60m', '30m', '15m', '10m', '5m', '3m', '1m'];

/** 전략의 봉(분)과 같은 차트. 차트에 없는 길이면 그보다 짧은 것 가운데 가장 긴 것 */
export const timeframeOf = (minutes: number): Timeframe => FRAMES.find((tf) => parseInt(tf) <= minutes) ?? '1m';

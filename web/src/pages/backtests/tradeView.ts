import type { Epoch, Timeframe } from '../../api/types';

const SECONDS: Partial<Record<Timeframe, number>> = {
  '1m': 60, '3m': 180, '5m': 300, '10m': 600, '15m': 900, '30m': 1_800, '60m': 3_600,
};

/** t 가 들어 있는 봉이 끝나는 시각. 하루보다 짧은 봉은 모두 정시에서 똑같이 나뉜다 */
export function barClose(t: Epoch, tf: Timeframe, later = 0): Epoch {
  const length = SECONDS[tf];
  if (!length) throw new RangeError(`하루보다 짧은 봉만 쓸 수 있다: ${tf}`);
  return (Math.floor(t / length) + 1 + later) * length;
}

/**
 * 백테스트 기간이 한 화면에 들어오는 봉의 길이. 거래일 수로 고른다.
 * 한 번에 읽는 봉(600개)에 기간이 대체로 들어오게 한다. 하루의 1분봉은 정규장 밖까지 700개쯤이다.
 */
export const frameForDays = (days: number): Timeframe => (days <= 1 ? '1m' : days <= 4 ? '5m' : '30m');

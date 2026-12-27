import type { Epoch, Timeframe, Trade } from '../../api/types';

const SECONDS: Partial<Record<Timeframe, number>> = {
  '1m': 60, '3m': 180, '5m': 300, '10m': 600, '15m': 900, '30m': 1_800, '60m': 3_600,
};

/** t 가 들어 있는 봉이 끝나는 시각. 하루보다 짧은 봉은 모두 정시에서 똑같이 나뉜다 */
export function barClose(t: Epoch, tf: Timeframe, later = 0): Epoch {
  const length = SECONDS[tf];
  if (!length) throw new RangeError(`하루보다 짧은 봉만 쓸 수 있다: ${tf}`);
  return (Math.floor(t / length) + 1 + later) * length;
}

/** 판 뒤로 이만큼의 봉까지 보여 준다. 차트에는 봉이 120개쯤 들어가므로 거래가 가운데쯤 온다 */
export const BARS_AFTER = 40;

/** 산 때와 판 때가 한 화면에 들어오는 가장 짧은 봉. end 는 판 시각이고, 팔지 않았으면 백테스트가 끝난 시각이다 */
export function frameFor({ buy_t }: Pick<Trade, 'buy_t'>, end: Epoch): Timeframe {
  const minutes = (end - buy_t) / 60;
  return minutes <= 60 ? '1m' : minutes <= 300 ? '5m' : '30m';
}

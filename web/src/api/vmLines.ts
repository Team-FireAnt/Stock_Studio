import type { Alchemy, Candle } from '../../../alchemy/browser/alchemy.js';

/**
 * 차트의 지표를 VM 으로 계산한다(#139). Web Worker(vmWorker.ts)가 부른다.
 * prices 에는 봉마다 시가, 고가, 저가, 종가, 거래량, 거래대금이 차례로 적혀 있다.
 */

/** 봉 하나에 적힌 숫자의 수: 시가, 고가, 저가, 종가, 거래량, 거래대금 */
const FIELDS = 6;
const CODE = '000000';
/** VM 은 소수 여섯 자리까지 읽는다 */
const tidy = (v: number) => (Number.isInteger(v) ? v : Number(v.toFixed(6)));
const iso = (minute: number) => new Date(minute * 60_000).toISOString();

/**
 * 지표를 계산할 봉. VM 은 봉의 길이가 코드에 적힌 것(1분)과 같아야 받으므로, 시각은 1분 간격으로 지어 넣는다.
 * 지표는 봉의 순서만 보기 때문에 값은 달라지지 않는다.
 */
function candlesOf(prices: Float64Array): Candle[] {
  const candles: Candle[] = [];
  for (let i = 0, at = 0; at < prices.length; i++, at += FIELDS) {
    candles.push({
      code: CODE, time: iso(i), bar_close_time: iso(i + 1), prev_close: null,
      open: tidy(prices[at]!), high: tidy(prices[at + 1]!), low: tidy(prices[at + 2]!), close: tidy(prices[at + 3]!),
      volume: Math.round(prices[at + 4]!), traded_value: Math.round(prices[at + 5]!),
    });
  }
  return candles;
}

interface Drawn {
  ok: boolean;
  plots: { points: { value: number | null }[] }[];
  errors: { message: string }[];
}

/** 코드(source)를 봉에 돌려, plot 을 적은 순서대로 봉마다 값 하나씩인 선들을 준다. 값없음은 NaN 이다 */
export async function linesOf(alchemy: Alchemy, source: string, prices: Float64Array): Promise<Float64Array[]> {
  const result = await alchemy.run<Drawn>({ source, codes: [CODE], leader: null, cash: 1, candles: candlesOf(prices) });
  if (!result.ok) throw new Error(result.errors.map((e) => e.message).join(' '));
  return result.plots.map((plot) => Float64Array.from(plot.points, (point) => point.value ?? NaN));
}


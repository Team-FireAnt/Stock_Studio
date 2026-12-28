import { describe, expect, it } from 'vitest';
import type { BarTuple } from '../api/types';
import { kstEpoch } from '../format';
import { CLOSE, column } from './bars';
import { computeStudy, newStudy, warmup, type Study } from './studies';

const open = kstEpoch('2026-12-24', '09:00');
/** 종가가 100,000 원에서 아무렇게나 오르내리는 봉. 처음에는 멀리 떨어진 가격에서 시작한다 */
const bars = Array.from({ length: 6_000 }, (_, i): BarTuple => {
  const close = 100_000 + Math.round(3_000 * Math.sin(i / 37) + 1_500 * Math.sin(i / 7.3) + (i < 300 ? 20_000 : 0));
  return [open + i * 60, close, close + 100, close - 100, close, 10, 1];
});
/** 앞의 from 개를 읽지 않았을 때 마지막 봉의 값들 */
const lastValues = (study: Study, from: number) => {
  const read = bars.slice(from);
  const { layer } = computeStudy(study, { bars: read, closes: column(read, CLOSE), days: [], tf: '1m' });
  return layer.lines.map((l) => l.values.at(-1)!);
};

describe('앞에 있어야 하는 봉 수', () => {
  it.each([
    ['ema 20', newStudy('ema')], ['ema 400', newStudy('ema', { length: 400 })],
    ['macd', newStudy('macd')], ['macd 200 400 100', newStudy('macd', { fast: 200, slow: 400, signal: 100 })],
    ['rsi', newStudy('rsi')], ['rsi 400', newStudy('rsi', { length: 400 })],
    ['sma 400', newStudy('sma', { length: 400 })], ['볼린저밴드', newStudy('bollinger')],
  ])('%s: 그만큼만 읽어도 처음부터 읽은 것과 값이 같다', (_, study) => {
    const digit = study.kind === 'rsi' ? 0.05 : 0.5; // 화면에 적는 마지막 자리의 절반
    const all = lastValues(study, 0);
    lastValues(study, bars.length - 1 - warmup(study)).forEach((v, i) => expect(Math.abs(v - all[i]!)).toBeLessThan(digit));
  });
});

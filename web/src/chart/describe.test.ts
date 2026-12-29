import { expect, it } from 'vitest';
import type { BarTuple } from '../api/types';
import { kstEpoch } from '../format';
import { chartLabel, describeBar, summarize } from './describe';
import { buildModel } from './model';
import { newStudy } from './studies';

const open = kstEpoch('2026-12-24', '09:00');
const bars: BarTuple[] = [[open, 160_000, 161_000, 159_500, 160_800, 1_200, 1], [open + 60, 160_800, 164_600, 160_700, 164_500, 3_400, 1]];
const model = buildModel({ symbol: '042700', tf: '1m', bars, prevClose: 160_800, studies: [newStudy('sma', { length: 2 }), newStudy('bollinger')] });

it('종목, 봉 길이, 마지막 가격을 이름으로 쓴다', () => {
  expect(chartLabel(model, '한미반도체')).toBe('한미반도체 1분봉 차트, 마지막 가격 164,500원, 전날보다 +2.30%');
  expect(chartLabel(buildModel({ symbol: 'A', tf: '1d', bars: [] }), '가')).toBe('가 일봉 차트, 봉 없음');
});

it('멈춰 있으면 그날의 끝이 아니라 멈춘 봉의 가격과 지표를 읽는다', () => {
  const stopped = buildModel({ symbol: 'A', tf: '1m', bars, prevClose: 160_000, cursor: open + 60, studies: [newStudy('ema', { length: 2 }), newStudy('sma', { length: 1 })] });
  expect(chartLabel(stopped, '가')).toBe('가 1분봉 차트, 멈춘 봉의 가격 160,800원, 전날보다 +0.50%');
  expect(summarize(stopped)).toContain('멈춘 봉의 지표: 이동평균 1 160,800.');
});

it('봉 하나를 한 줄로 읽는다', () => {
  expect(describeBar(model, 0)).toBe('12-24 (목) 09:01, 시가 160,000, 고가 161,000, 저가 159,500, 종가 160,800, 전날보다 0.00%, 거래량 1,200');
  expect(describeBar(model, 9)).toBe('');
});

it('구간, 최고가와 최저가, 지표의 마지막 값을 요약한다', () => {
  const text = summarize(model);
  expect(text).toContain('12-24 (목) 09:01부터 12-24 (목) 09:02까지 봉 2개.');
  expect(text).toContain('가장 높은 가격 164,600원, 가장 낮은 가격 159,500원.');
  expect(text).toContain('마지막 봉의 지표: 이동평균 2 162,650.');
  expect(summarize(buildModel({ symbol: 'A', tf: '1m', bars: [] }))).toBe('');
});

it('단위에 맞는 말로 읽는다. 주봉은 지난주와, 틱은 전날과 견준다', () => {
  const week = (day: string, close: number): BarTuple => [kstEpoch(day, '09:00'), 100, 120, 90, close, 7, 1];
  const weeks = buildModel({ symbol: 'A', tf: '1w', bars: [week('2026-12-14', 100), week('2026-12-21', 110)] });
  expect(chartLabel(weeks, '가')).toBe('가 주봉 차트, 마지막 가격 110원, 지난주보다 +10.00%');
  expect(describeBar(weeks, 1)).toBe('2026-12-21 주, 시가 100, 고가 120, 저가 90, 종가 110, 지난주보다 +10.00%, 거래량 7');
  const tick: BarTuple = [open + 7.0002, 110, 110, 110, 110, 3, 330];
  const ticks = buildModel({ symbol: 'A', tf: 'tick', bars: [tick], prevClose: 100 });
  expect(chartLabel(ticks, '가')).toBe('가 틱 차트, 마지막 가격 110원, 전날보다 +10.00%');
  expect(describeBar(ticks, 0)).toBe('12-24 (목) 09:00:07, 체결가 110, 전날보다 +10.00%, 수량 3');
  expect(summarize(ticks)).toContain('12-24 (목) 09:00:07까지 체결 1건.');
});

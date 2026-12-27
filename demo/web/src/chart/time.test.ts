import { describe, expect, it } from 'vitest';
import type { MinuteFrame, PeriodFrame, Timeframe } from '../api/types';
import { kstEpoch } from '../format';
import {
  barEnd, barTime, clock, countdown, dayEnd, dayOf, dayOpen, dayStarts, frameName, isMinutes, isPeriod, minuteOf, periodOf, periodStart,
  sessionBar, sessionTime, TF_LABEL,
} from './time';

const FRAMES = Object.keys(TF_LABEL) as Timeframe[];

it('단위를 분봉과 달력을 따르는 봉과 틱으로 나눈다', () => {
  expect(FRAMES.filter(isMinutes)).toEqual(['1m', '3m', '5m', '10m', '15m', '30m', '60m', '120m', '240m']);
  expect(FRAMES.filter(isPeriod)).toEqual(['1d', '1w', '1mo', '1y']);
  expect(['5m', '1d', '1w', '1mo', '1y', 'tick'].map((tf) => frameName(tf as Timeframe))).toEqual(['5분봉', '일봉', '주봉', '월봉', '년봉', '틱']);
});

describe('한국 시간', () => {
  it('날짜와 분을 한국 시간으로 센다', () => {
    const open = kstEpoch('2026-12-24', '09:00');
    expect(minuteOf(open)).toBe(540);
    expect(dayOf(open)).toBe(dayOf(kstEpoch('2026-12-24', '00:00')));
    expect(dayOf(kstEpoch('2026-12-24', '23:59'))).toBe(dayOf(open));
    expect(dayOf(kstEpoch('2026-12-25', '00:00'))).toBe(dayOf(open) + 1);
    expect(dayEnd(open)).toBe(kstEpoch('2026-12-25', '00:00'));
    expect([open, open - 540 * 60, kstEpoch('2026-12-24', '23:59')].map(dayOpen)).toEqual([open, open, open]);
  });
  it('하루의 첫 봉을 찾는다', () => {
    const at = [['12-23', '15:19'], ['12-23', '15:30'], ['12-24', '08:00'], ['12-24', '09:00']] as const;
    expect(dayStarts(at.map(([day, time]) => [kstEpoch(`2026-${day}`, time), 1, 1, 1, 1, 1, 1]))).toEqual([0, 2]);
    expect(dayStarts([])).toEqual([]);
  });
  it('글자로 적는다', () => {
    const t = kstEpoch('2026-12-23', '10:07');
    expect(barTime(t, '1m')).toBe('12-23 (수) 10:07');
    expect(barTime(t + 12, '1m')).toBe('12-23 (수) 10:07:12');
    expect(barTime(t, '1d')).toBe('2026-12-23 (수)');
    expect(barTime(kstEpoch('2026-12-21', '09:00'), '1w')).toBe('2026-12-21 주');
    expect(barTime(kstEpoch('2026-12-01', '09:00'), '1mo')).toBe('2026-12');
    expect(barTime(kstEpoch('2026-01-01', '09:00'), '1y')).toBe('2026');
    expect([t, t + 7.0012].map((at) => barTime(at, 'tick'))).toEqual(['12-23 (수) 10:07:00', '12-23 (수) 10:07:07']);
    expect([clock(t), clock(t + 2)]).toEqual(['10:07', '10:07:02']);
    expect([0, 31.2, 60, 3_599, 3_912].map(countdown)).toEqual(['00:00', '00:32', '01:00', '59:59', '1:05:12']);
  });
});

describe('봉이 끝나는 시각', () => {
  it.each<[string, Timeframe, string]>([
    ['10:07', '1m', '10:08'], ['10:05', '5m', '10:10'], ['15:00', '60m', '15:31'], ['15:30', '1m', '15:31'],
    ['15:30', '5m', '15:31'], ['09:00', '1d', '15:31'], ['08:00', '60m', '09:00'], ['15:40', '60m', '16:00'], ['19:00', '60m', '20:00'],
  ])('%s 에 시작한 %s 봉은 %s 에 끝난다', (start, tf, end) => {
    expect(barEnd(kstEpoch('2026-12-24', start), tf)).toBe(kstEpoch('2026-12-24', end));
  });
  it.each<[string, Timeframe, string]>([
    ['13:00', '120m', '15:00'], ['15:00', '120m', '15:31'], ['13:00', '240m', '15:31'], ['15:40', '240m', '17:00'], ['17:00', '240m', '20:00'],
  ])('%s 에 시작한 %s 봉은 %s 에 끝난다', (start, tf, end) => {
    expect(barEnd(kstEpoch('2026-12-24', start), tf)).toBe(kstEpoch('2026-12-24', end));
  });
  it.each<[string, Timeframe, string]>([
    ['2026-12-21', '1w', '2026-12-28'], ['2026-12-28', '1w', '2027-01-04'], ['2026-12-01', '1mo', '2027-01-01'], ['2028-02-01', '1mo', '2028-03-01'],
    ['2026-01-01', '1y', '2027-01-01'],
  ])('%s 의 %s 봉은 %s 의 0시에 끝난다', (start, tf, end) => {
    expect(barEnd(kstEpoch(start, '09:00'), tf)).toBe(kstEpoch(end));
  });
  it('틱은 그 초의 끝에 끝난다', () => {
    const t = kstEpoch('2026-12-24', '10:31') + 7;
    expect([t, t + 0.0003].map((at) => barEnd(at, 'tick'))).toEqual([t + 1, t + 1]);
  });
});

describe('기간의 번호', () => {
  const week = ['2026-12-18', '2026-12-19', '2026-12-20', '2026-12-21', '2026-12-22']; // 금 토 일 월 화
  it('바로 다음 날, 주, 달, 해의 번호는 1 크다. 날은 주말을 세지 않는다', () => {
    const from = (tf: PeriodFrame, days: string[]) => days.map((d) => periodOf(kstEpoch(d, '10:00'), tf) - periodOf(kstEpoch(days[0]!, '10:00'), tf));
    expect(from('1d', week)).toEqual([0, 1, 1, 1, 2]);
    expect(from('1w', week)).toEqual([0, 0, 0, 1, 1]);
    expect(from('1mo', ['2026-11-30', '2026-12-01', '2026-12-31', '2027-01-01', '2028-01-31'])).toEqual([0, 1, 1, 2, 14]);
    expect(from('1y', ['2026-01-01', '2026-12-31', '2027-01-01'])).toEqual([0, 0, 1]);
  });
  it('번호로 봉의 시각을 되찾는다', () => {
    const back = (tf: PeriodFrame, day: string) => periodStart(periodOf(kstEpoch(day, '14:00'), tf), tf);
    expect(back('1d', '2026-12-24')).toBe(kstEpoch('2026-12-24', '09:00'));
    expect(back('1w', '2026-12-24')).toBe(kstEpoch('2026-12-21', '09:00'));
    expect(back('1w', '2027-01-01')).toBe(kstEpoch('2026-12-28', '09:00'));
    expect(back('1mo', '2026-12-24')).toBe(kstEpoch('2026-12-01', '09:00'));
    expect(back('1y', '2026-12-24')).toBe(kstEpoch('2026-01-01', '09:00'));
  });
  it.each<[MinuteFrame, string, string]>([['1m', '15:30', '15:20'], ['5m', '10:07', '10:05'], ['60m', '15:30', '15:00'], ['240m', '14:00', '13:00']])(
    '%s 봉의 번호도 시각으로 되돌린다', (tf, time, start) => {
      const n = sessionBar(kstEpoch('2026-12-23', time), tf);
      expect(sessionTime(n, tf)).toBe(kstEpoch('2026-12-23', start));
      expect(sessionBar(sessionTime(n + 1, tf), tf)).toBe(n + 1);
    });
  it('하루의 마지막 봉 다음은 다음 거래일의 첫 봉이다', () => {
    const friday = sessionBar(kstEpoch('2026-12-18', '15:30'), '1m');
    expect(sessionTime(friday + 1, '1m')).toBe(kstEpoch('2026-12-21', '09:00'));
  });
});

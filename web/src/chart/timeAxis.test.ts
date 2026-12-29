import { describe, expect, it } from 'vitest';
import type { BarTuple, Epoch, PeriodFrame } from '../api/types';
import { kstEpoch } from '../format';
import { dayStarts, periodOf, periodStart } from './time';
import { timeTicks } from './timeAxis';

const bar = (t: Epoch): BarTuple => [t, 1, 1, 1, 1, 1, 1];

/** 정규장의 봉. 1분봉이면 09:00~15:19 와 15:30, 하루 381개다. */
function session(days: string[], minutes: number): BarTuple[] {
  return days.flatMap((day) => {
    const out: BarTuple[] = [];
    for (let m = 0; m < 380; m += minutes) out.push(bar(kstEpoch(day, '09:00') + m * 60));
    if (minutes < 60) out.push(bar(kstEpoch(day, '15:30')));
    return out;
  });
}

describe('분봉과 일봉의 시간 축', () => {
  const DAYS = ['2026-12-21', '2026-12-22', '2026-12-23', '2026-12-24'];
  const bars = session(DAYS, 1);
  const days = dayStarts(bars);
  const labels = (from: number, to: number, barW: number) => timeTicks(bars, days, '1m', from, to, barW).map((t) => t.label);

  it('넓게 볼수록 간격이 넓어지고, 날짜가 바뀌는 봉에는 날짜를 적는다', () => {
    expect(labels(1_143, 1_172, 24)).toEqual(['12-24', '09:03', '09:06', '09:09', '09:12', '09:15', '09:18', '09:21', '09:24', '09:27', '09:30']); // 봉이 끝나는 시각이다
    const tens = ['09:10', '09:20', '09:30', '09:40', '09:50', '10:00', '10:10', '10:20', '10:30', '10:40', '10:50', '11:00'];
    expect(labels(1_143, 1_263, 7)).toEqual(['12-24', ...tens]);
    const quarters = ['09:15', '09:30', '09:45', '10:00', '10:15', '10:30', '10:45', '11:00', '11:15'];
    expect(labels(700, 900, 4)).toEqual(['14:30', '14:45', '15:00', '12-23', ...quarters]);
  });

  it('같은 봉에는 어디를 보고 있든 같은 글자가 붙는다', () => {
    const near = new Map(timeTicks(bars, days, '1m', 700, 900, 4).map((t) => [t.index, t.label]));
    for (const t of timeTicks(bars, days, '1m', 733, 933, 4)) if (t.index <= 900) expect(near.get(t.index)).toBe(t.label);
  });

  it('글자 사이가 너무 붙지 않는다', () => {
    for (const barW of [0.1, 0.4, 1, 2.3, 5, 11, 30, 48]) {
      const ticks = timeTicks(bars, days, '1m', 0, bars.length - 1, barW);
      for (let i = 1; i < ticks.length; i++) expect((ticks[i]!.index - ticks[i - 1]!.index) * barW).toBeGreaterThanOrEqual(45);
    }
  });

  it('일봉은 주, 달, 해가 바뀌는 자리에 적는다', () => {
    const isWeekday = (b: BarTuple) => ![0, 6].includes(new Date(b[0] * 1_000).getUTCDay());
    const daily = Array.from({ length: 800 }, (_, i) => bar(kstEpoch('2024-11-01', '09:00') + i * 86_400)).filter(isWeekday);
    const starts = dayStarts(daily);
    const look = (barW: number, to = daily.length - 1) => timeTicks(daily, starts, '1d', 0, to, barW).map((t) => t.label);
    expect(look(20, 25)).toEqual(['11-04', '11-11', '11-18', '11-25', '12월']);
    expect(look(4).slice(0, 4)).toEqual(['12월', '2025년', '2월', '3월']);
    expect(look(0.5)).toEqual(['2025년', '7월', '2026년', '7월', '2027년']);
    expect(look(0.4)).toEqual(['2025년', '2026년', '2027년']);
  });

  it('봉이 없거나 한두 개뿐이어도 된다', () => {
    expect(timeTicks([], [], '1m', 0, -1, 8)).toEqual([]);
    const one = [bar(kstEpoch('2026-12-24', '11:36'))];
    expect(timeTicks(one, [0], '1m', 0, 0, 40)).toEqual([{ index: 0, label: '11:37', major: false }]);
  });

  it('장 시작 전과 마감 뒤의 봉까지 있으면 하루가 넓어서 그만큼 촘촘히 적는다', () => {
    // 2026-12-07 월요일부터 14거래일. 봉은 장이 바뀌는 때에도 끊긴다
    const every = (times: string[]) => [7, 8, 9, 10, 11, 14, 15, 16, 17, 18, 21, 22, 23, 24]
      .flatMap((d) => times.map((time) => bar(kstEpoch(`2026-12-${String(d).padStart(2, '0')}`, time))));
    // 하루가 다섯 개, 봉 하나가 4px 이면 한 주가 100px 이라 주마다 적을 수 있다
    const fours = every(['08:00', '09:00', '13:00', '15:40', '17:00']);
    expect(timeTicks(fours, dayStarts(fours), '240m', 10, 69, 4).map((t) => t.label)).toEqual(['12-14', '12-21']);
    // 하루가 열세 개, 5px 이면 65px 이라 날마다 적을 수 있다
    const hours = every(['08:00', '09:00', '10:00', '11:00', '12:00', '13:00', '14:00', '15:00', '15:40', '16:00', '17:00', '18:00', '19:00']);
    expect(timeTicks(hours, dayStarts(hours), '60m', 140, 181, 5).map((t) => t.label)).toEqual(['12-22', '12-23', '12-24']);
  });

  it('보이는 사이에 달이 바뀌지 않으면 마지막 봉의 날짜를 적는다', () => {
    const two = session(DAYS, 120);
    expect(timeTicks(two, dayStarts(two), '120m', 4, 15, 1).map((t) => t.label)).toEqual(['12-24']);
  });

  it('두 시간과 네 시간 봉은 봉마다 시각을 적고, 좁아지면 날짜만 적는다', () => {
    const two = session(DAYS, 120); // 09, 11, 13, 15시
    const look = (barW: number) => timeTicks(two, dayStarts(two), '120m', 0, two.length - 1, barW).map((t) => t.label);
    expect(look(60).slice(0, 5)).toEqual(['12-21', '13:00', '15:00', '12-22', '13:00']); // 11~13시 봉에 13:00 을 적는다
    expect(look(20)).toEqual(['12-21', '12-22', '12-23', '12-24']);
  });
});

describe('주·월·년 봉의 시간 축', () => {
  /** first 가 든 기간부터 count 개 */
  const periods = (tf: PeriodFrame, first: string, count: number) =>
    Array.from({ length: count }, (_, i) => bar(periodStart(periodOf(kstEpoch(first, '09:00'), tf) + i, tf)));
  const labels = (tf: PeriodFrame, bars: BarTuple[], barW: number) =>
    timeTicks(bars, dayStarts(bars), tf, 0, bars.length - 1, barW).map((t) => `${t.index} ${t.label}`);

  it('주봉에는 달과 해가 바뀌는 주에 적는다. 달의 첫 주는 월요일이 그달에 든 주다', () => {
    const weeks = periods('1w', '2026-10-26', 14); // 10-26, 11-02, 11-09, …, 12-07, …, 2027-01-04, …
    expect(labels('1w', weeks, 20)).toEqual(['1 11월', '6 12월', '10 2027년']);
    expect(labels('1w', periods('1w', '2026-01-05', 104), 8)).toEqual([
      '0 2026년', '13 4월', '26 7월', '39 10월', '52 2027년', '65 4월', '78 7월', '91 10월',
    ]);
    expect(labels('1w', periods('1w', '2026-01-05', 104), 4)).toEqual(['0 2026년', '26 7월', '52 2027년', '78 7월']);
  });
  it('월봉에는 해를, 가까이 보면 석 달마다 달을 함께 적는다', () => {
    const months = periods('1mo', '2024-11-01', 26); // 2026-12 까지
    expect(labels('1mo', months, 8)).toEqual(['2 2025년', '14 2026년']);
    expect(labels('1mo', months, 24).slice(0, 5)).toEqual(['2 2025년', '5 4월', '8 7월', '11 10월', '14 2026년']);
  });
  it('년봉에는 두 해나 다섯 해마다 적는다', () => {
    const years = periods('1y', '2017-01-01', 10); // 2026 까지
    expect(labels('1y', years, 40)).toEqual(['1 2018년', '3 2020년', '5 2022년', '7 2024년', '9 2026년']);
    expect(labels('1y', years, 13)).toEqual(['3 2020년', '8 2025년']);
  });
  it('봉이 하나여도 언제인지 적는다', () => {
    expect(labels('1y', periods('1y', '2025-01-01', 1), 40)).toEqual(['0 2025년']);
    expect(labels('1mo', periods('1mo', '2026-12-01', 1), 40)).toEqual(['0 2026-12']);
    expect(labels('1w', periods('1w', '2026-12-21', 1), 40)).toEqual(['0 12-21']);
  });
});

describe('틱의 시간 축', () => {
  const at = (time: string, second = 0, day = '2026-12-24') => kstEpoch(day, time) + second;
  /** 같은 초의 체결은 만분의 1초씩 뒤다 */
  const trades = (seconds: number[]) => seconds.map((t, i) => bar(t + (i - seconds.indexOf(t)) / 10_000));
  const look = (bars: BarTuple[], barW: number, from = 0, to = bars.length - 1) => timeTicks(bars, dayStarts(bars), 'tick', from, to, barW);

  it('분이 바뀌는 체결에는 분까지, 그 사이에는 초까지 적는다', () => {
    const every2s = trades(Array.from({ length: 90 }, (_, i) => at('10:30', 30) + i * 2)); // 10:30:30 부터 3분
    // 22px 이면 글자 사이가 3개이고 묶음은 5개(10초)다. 묶음의 앞 두 체결 가운데 반듯한 시각이 시작되는 것을 고른다. 맨 앞 체결은 그런지 알 수 없다
    expect(look(every2s, 22, 0, 24).map((t) => `${t.index} ${t.label}`)).toEqual(['1 10:30:32', '5 10:30:40', '10 10:30:50', '15 10:31', '20 10:31:10']);
  });
  it('체결이 뜸하면 분까지만, 날이 바뀌면 날짜를 적는다', () => {
    const quiet = trades([
      at('15:10', 5, '2026-12-23'), at('15:19', 40, '2026-12-23'), at('09:00', 1), at('09:07', 12), at('09:31', 3),
      at('09:31', 9), at('09:52', 30), at('10:15'), at('10:15'), at('10:40', 41),
    ]);
    // 48px 이면 세 개마다 하나씩이다. 3번은 날짜에 너무 가까워 뺀다
    expect(look(quiet, 48).map((t) => [t.index, t.label, t.major])).toEqual([
      [0, '15:10:05', false], [2, '12-24', true], [6, '09:52', false], [9, '10:40', false],
    ]);
  });
  it('한 초에 체결이 몰리면 같은 시각을 되풀이해 적지 않는다', () => {
    const burst = trades([...Array<number>(100).fill(at('10:31', 7)), ...Array<number>(20).fill(at('10:31', 8))]);
    const labels = look(burst, 8).map((t) => t.label);
    expect(labels).toEqual(['10:31:07', '10:31:08']);
  });

  /** 1초에 0~12건. 어디서나 똑같이 만들어지는 들쭉날쭉한 체결 */
  const uneven = trades(Array.from({ length: 1_500 }, (_, s) => Array<number>((s * s * 7 + s * 3) % 13).fill(at('10:00', s))).flat());
  it('글자가 겹치지 않는다', () => {
    for (const barW of [0.2, 1, 3, 8, 17, 48]) {
      const ticks = look(uneven, barW);
      expect(ticks.length).toBeGreaterThan(3);
      for (let i = 1; i < ticks.length; i++) expect((ticks[i]!.index - ticks[i - 1]!.index) * barW).toBeGreaterThanOrEqual(64);
    }
  });
  it('같은 체결에는 어디를 보고 있든 같은 글자가 붙는다', () => {
    const all = new Map(look(uneven, 8).map((t) => [t.index, t.label]));
    for (const from of [137, 1_003, 4_444]) for (const t of look(uneven, 8, from, from + 120)) expect(all.get(t.index)).toBe(t.label);
  });
});

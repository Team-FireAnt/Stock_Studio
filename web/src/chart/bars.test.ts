import { describe, expect, it } from 'vitest';
import type { BarTuple, Timeframe } from '../api/types';
import { kstEpoch } from '../format';
import {
  barAt, barDirection, barDuring, CLOSE, closedCount, column, countBefore, endOf, lastAtOrBefore, mergeBar, mergePage, previousCloses, startsAtOpen,
  shownTime, TIME, VOLUME, withDay,
} from './bars';
import { dayStarts } from './time';

const at = (time: string, day = '2026-12-24') => kstEpoch(day, time);
const bar = (t: number, close = 100, volume = 10): BarTuple => [t, 100, Math.max(100, close), Math.min(100, close), close, volume, close * volume];

const bars = [bar(at('15:18')), bar(at('15:19')), bar(at('15:30'))];

describe('봉 찾기', () => {
  it('시각이 속한 봉을 찾는다. 동시호가 시간에는 봉이 없다', () => {
    expect([at('15:17'), at('15:18') + 59, at('15:25'), at('15:30') + 7].map((t) => barAt(bars, '1m', t))).toEqual([-1, 0, -1, 2]);
    expect([at('15:17'), at('15:25'), at('20:00')].map((t) => lastAtOrBefore(bars, t))).toEqual([-1, 1, 2]);
    expect(lastAtOrBefore([], 1)).toBe(-1);
  });
  it('일봉과 주봉은 그날의 어느 시각이든 담는다. 봉의 시각은 09:00 이다', () => {
    const times = [at('08:30'), at('10:00'), at('18:00'), at('10:00', '2026-12-25')];
    expect(times.map((t) => barAt([bar(at('09:00'))], '1d', t))).toEqual([0, 0, 0, -1]);
    const weeks = [bar(at('09:00', '2026-12-14')), bar(at('09:00', '2026-12-21'))];
    expect([at('08:30', '2026-12-21'), at('10:00', '2026-12-25'), at('19:59', '2026-12-18')].map((t) => barAt(weeks, '1w', t))).toEqual([1, 1, 0]);
  });
  it('시각보다 먼저 시작한 봉을 센다. 같은 초의 체결도 가른다', () => {
    const ticks = [bar(100), bar(100.0001), bar(100.0002), bar(101)];
    expect([100, 100.0001, 100.0002, 101, 102].map((t) => countBefore(ticks, t))).toEqual([0, 1, 2, 3, 4]);
  });
  it('다른 차트가 가리키는 동안의 봉을 찾는다', () => {
    const during = (list: BarTuple[], tf: Timeframe, start: number, seconds: number) => barDuring(list, tf, start, start + seconds);
    const DAY = 86_400;
    // 새해 첫날이 든 주(2025-12-29 월요일부터)와, 1월 1일이 휴일이라 2일부터 있는 일봉
    const days = [bar(at('09:00', '2025-12-30')), bar(at('09:00', '2026-01-02')), bar(at('09:00', '2026-01-05'))];
    expect(during(days, '1d', at('09:00', '2025-12-29'), 7 * DAY - 9 * 3_600)).toBe(0); // 월요일의 봉이 없으면 그 주의 첫 봉
    expect(during(days, '1d', at('09:00', '2026-01-01'), 31 * DAY - 9 * 3_600)).toBe(1);
    expect(during(days, '1d', at('09:00', '2026-01-01'), 6.5 * 3_600)).toBe(-1); // 하루만 가리키면 그날에는 봉이 없다
    const weeks = [bar(at('09:00', '2025-12-22')), bar(at('09:00', '2025-12-29'))];
    expect(during(weeks, '1w', at('10:07', '2025-12-31'), 60)).toBe(1);
    const ticks = [bar(at('15:19') + 58), bar(at('15:19') + 58.0001), bar(at('15:30') + 1)];
    expect(during(ticks, 'tick', at('15:19'), 60)).toBe(0); // 그 1분의 첫 체결
    expect(during(ticks, 'tick', at('15:19') + 58, 1)).toBe(0);
    expect(during(ticks, 'tick', at('15:25'), 1)).toBe(1); // 체결이 없던 초에는 바로 앞의 체결이 그때의 가격이다
    expect(during(ticks, 'tick', at('09:00'), 1)).toBe(-1);
    expect(during(ticks, 'tick', at('09:00', '2026-12-25'), 1)).toBe(-1);
  });
  it('그 시각까지 끝난 봉만 센다', () => {
    const times = [at('15:18') + 59, at('15:19'), at('15:19') + 1, at('15:20'), at('15:30') + 59, at('15:31')];
    expect(times.map((t) => closedCount(bars, '1m', t))).toEqual([0, 1, 1, 2, 2, 3]);
    expect(closedCount([bar(at('09:00', '2026-12-23')), bar(at('09:00'))], '1d', at('10:00'))).toBe(1); // 오늘의 일봉은 아직 끝나지 않았다
  });
  it('값 하나씩만 뽑는다', () => expect([...column(bars, CLOSE)]).toEqual([100, 100, 100]));
});

describe('봉의 방향', () => {
  it('시가와 종가가 같으면 앞 봉의 종가와 견준다', () => {
    const list = [bar(1, 100), bar(2, 105), bar(3, 95), bar(4, 100), bar(5, 100), [6, 90, 90, 90, 90, 1, 1] satisfies BarTuple];
    expect(list.map((_, i) => barDirection(list, i))).toEqual([0, 1, -1, 1, 0, -1]);
  });
});

describe('전일 종가', () => {
  const two = [
    bar(at('15:19', '2026-12-23'), 110), bar(at('15:30', '2026-12-23'), 120), bar(at('16:00', '2026-12-23'), 130),
    bar(at('09:00'), 125), bar(at('09:01'), 126),
  ];
  const days = dayStarts(two);
  it('앞날은 봉에서, 마지막 날은 서버가 준 값에서 읽는다. 시간외 체결은 종가가 아니다', () => {
    expect([...previousCloses(two, days, null)]).toEqual([NaN, NaN, NaN, 120, 120]);
    expect([...previousCloses(two, days, 121)]).toEqual([NaN, NaN, NaN, 121, 121]);
  });
  it('앞이 잘려 장 마감 뒤의 봉만 남은 날의 종가는 모른다', () => {
    const cut = two.slice(2);
    expect([...previousCloses(cut, dayStarts(cut), null)]).toEqual([NaN, NaN, NaN]);
  });
  it('일봉부터는 바로 앞 봉의 종가다', () => {
    const weeks = [bar(at('09:00', '2026-12-07'), 110), bar(at('09:00', '2026-12-14'), 120), bar(at('09:00', '2026-12-21'), 130)];
    expect([...previousCloses(weeks, dayStarts(weeks), null)]).toEqual([NaN, 110, 120]);
  });
  it('하루 누적값은 그날의 첫 봉부터 있을 때만 계산할 수 있다', () => {
    expect([startsAtOpen(two, '1m'), startsAtOpen(two.slice(3), '1m'), startsAtOpen([], '1m'), startsAtOpen(two, '1d')]).toEqual([false, true, false, true]);
    expect(startsAtOpen(two.slice(3), 'tick')).toBe(false); // 09:00 의 체결도 몇 번째인지 알 수 없다
  });
});

describe('실시간 봉 넣기', () => {
  const list = [bar(60, 100, 5), bar(120, 101, 5)];
  it('같은 시각이면 바꾸고 새 시각이면 붙인다. 받은 배열은 건드리지 않는다', () => {
    const replaced = mergeBar(list, bar(120, 102, 6));
    expect(replaced.map((b) => b[CLOSE])).toEqual([100, 102]);
    expect(replaced[0]).toBe(list[0]);
    expect(mergeBar(list, bar(180, 103)).map((b) => b[TIME])).toEqual([60, 120, 180]);
    expect(mergeBar(list, bar(90, 103)).map((b) => b[TIME])).toEqual([60, 90, 120]);
    expect(list.map((b) => b[CLOSE])).toEqual([100, 101]);
    expect(mergeBar([], bar(60))).toHaveLength(1);
  });
  it('바뀐 것이 없거나 늦게 도착한 옛 값이면 같은 배열을 돌려준다', () => {
    expect(mergeBar(list, bar(120, 101, 5))).toBe(list);
    expect(mergeBar(list, bar(120, 99, 4))).toBe(list);
  });
});

describe('다시 읽은 구간 합치기', () => {
  const held = [bar(60), bar(120), bar(180, 100, 3)];
  it('겹치는 봉은 거래량이 큰 쪽을 남기고 빠진 봉을 채운다', () => {
    const got = mergePage(held, [bar(120, 100, 12), bar(150), bar(180, 99, 1), bar(240)]);
    expect(got.map((b) => b[TIME])).toEqual([60, 120, 150, 180, 240]);
    expect([got[1]![VOLUME], got[3]![VOLUME]]).toEqual([12, 3]);
  });
  it('갖고 있던 봉이 없으면 읽은 것 그대로다', () => expect(mergePage([], held)).toBe(held));
});

describe('이번 주·달·해의 봉', () => {
  const day: BarTuple = [at('09:00'), 120, 135, 118, 130, 50, 6_400];
  it('앞의 날들에 그날의 봉을 더한다', () => {
    const rest: BarTuple = [at('09:00', '2026-12-21'), 100, 140, 95, 121, 1_000, 118_000];
    expect(withDay(rest, day, '1w')).toEqual([at('09:00', '2026-12-21'), 100, 140, 95, 130, 1_050, 124_400]);
    expect(withDay([...rest.slice(0, 2), 125, 119, 121, 1_000, 118_000] as unknown as BarTuple, day, '1w').slice(2, 4)).toEqual([135, 118]);
  });
  it('기간의 첫 거래일이면 그날의 봉과 같고, 시각은 월요일과 1일이다', () => {
    expect(withDay(null, day, '1w')).toEqual([at('09:00', '2026-12-21'), ...day.slice(1)]);
    expect(withDay(null, day, '1mo')[TIME]).toBe(at('09:00', '2026-12-01'));
    expect(withDay(null, day, '1y')[TIME]).toBe(at('09:00', '2026-01-01'));
  });
});

describe('봉이 끝나는 시각', () => {
  const start = kstEpoch('2026-12-24', '09:01');
  it('서버가 준 것이 있으면 그것을 쓰고, 없으면 계산한다', () => {
    expect(endOf([start, 1, 1, 1, 1, 1, 1], '1m')).toBe(start + 60);
    expect(endOf([start, 1, 1, 1, 1, 1, 1, start + 45], '1m')).toBe(start + 45);
  });
  it('분봉은 끝나는 시각을, 일봉과 틱은 시작 시각을 적는다', () => {
    expect(shownTime([start, 1, 1, 1, 1, 1, 1], '1m')).toBe(start + 60);
    expect(shownTime([start, 1, 1, 1, 1, 1, 1], '1d')).toBe(start);
    expect(shownTime([start, 1, 1, 1, 1, 1, 1], 'tick')).toBe(start);
  });
});

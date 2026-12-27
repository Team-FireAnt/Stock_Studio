import { describe, expect, it } from 'vitest';
import type { BarTuple } from '../api/types';
import { kstEpoch } from '../format';
import { distanceToSegment, hitShape, indexOfTime, measured, moveShape, moveTime, timeAt, type Project, type Shape } from './shapes';

const at = (time: string, day = '2026-12-24') => kstEpoch(day, time);
const bar = (t: number): BarTuple => [t, 1, 1, 1, 1, 1, 1];
/** 12-23 의 마지막 두 봉과 12-24 의 첫 세 봉 */
const bars = [bar(at('15:19', '2026-12-23')), bar(at('15:30', '2026-12-23')), bar(at('09:00')), bar(at('09:01')), bar(at('09:02'))];

describe('시각과 봉 번호', () => {
  it('봉 안팎에서 서로 되돌릴 수 있다', () => {
    for (let i = -5; i < 12; i++) expect(indexOfTime(bars, '1m', timeAt(bars, '1m', i))).toBe(i);
  });
  it('봉이 없는 시간이면 같은 날의 봉으로 보낸다', () => {
    expect(indexOfTime(bars, '1m', at('15:25', '2026-12-23'))).toBe(1); // 동시호가
    expect(indexOfTime(bars, '1m', at('18:00', '2026-12-23'))).toBe(1); // 장이 끝난 뒤
    expect(indexOfTime(bars, '1m', at('08:30'))).toBe(2); // 장이 열리기 전
  });
  it('아직 읽지 않은 옛 봉은 밤과 주말을 빼고 센다', () => {
    // 21일(월)과 22일(화)이 381개씩, 23일(수)은 09:00~15:18 에 379개
    expect(indexOfTime(bars, '1m', at('09:00', '2026-12-21'))).toBe(-(381 + 381 + 379));
    const monday = [bar(at('09:00', '2026-12-21')), bar(at('09:01', '2026-12-21'))];
    expect(indexOfTime(monday, '1m', at('15:30', '2026-12-18'))).toBe(-1); // 바로 앞 금요일의 마지막 봉
    expect(indexOfTime([bar(at('09:00'))], '1d', at('09:00', '2026-12-10'))).toBe(-10); // 두 주 전 목요일
    expect(indexOfTime([bar(at('09:00'))], '60m', at('15:00', '2026-12-23'))).toBe(-1);
  });
  it('봉 몇 개만큼 옮긴다. 옛 봉에 있는 점은 그 시간만큼만 옮긴다', () => {
    expect(moveTime(bars, '1m', at('09:00'), -1)).toBe(at('15:30', '2026-12-23'));
    expect(moveTime(bars, '1m', at('09:01'), 3)).toBe(at('09:04'));
    expect(moveTime(bars, '1m', at('10:00', '2026-12-21'), -5)).toBe(at('09:55', '2026-12-21'));
  });
  it('위아래로만 옮기면 시각은 그대로다', () => {
    expect(moveTime(bars, '1m', at('09:01') + 20, 0)).toBe(at('09:01') + 20);
  });
});

describe('봉의 단위를 바꾸면', () => {
  const day = (d: string) => bar(at('09:00', d));
  // 2026-12-25 는 쉬는 날이고, 2027-01-01 은 금요일이다
  const days = ['2026-12-23', '2026-12-24', '2026-12-28', '2026-12-31', '2027-01-04'].map(day);
  const weeks = ['2026-12-14', '2026-12-21', '2026-12-28'].map(day);

  it('분봉에서 그린 점은 그 시각이 든 봉에 붙는다', () => {
    const five = [bar(at('09:00')), bar(at('09:05')), bar(at('09:10'))];
    expect(indexOfTime(five, '5m', at('09:07'))).toBe(1);
    const drawn = [at('08:10'), at('10:07'), at('18:30')]; // 장 시작 전과 장 마감 뒤에 그은 것도 그날의 봉이다
    expect(drawn.map((t) => indexOfTime(days, '1d', t))).toEqual([1, 1, 1]);
    expect(drawn.map((t) => indexOfTime(weeks, '1w', t))).toEqual([1, 1, 1]);
    expect(indexOfTime([day('2026-12-24')], '1d', at('08:10'))).toBe(0);
  });
  it('기간의 첫날이 휴일인 봉에서 그린 점은 그 기간의 첫 거래일에 붙는다', () => {
    expect(indexOfTime(days, '1d', at('09:00', '2027-01-01'))).toBe(4); // 월봉과 년봉의 1월 1일
    expect(indexOfTime(days, '1d', at('09:00', '2026-12-25'))).toBe(2);
    expect(indexOfTime(bars, '1m', at('09:00', '2026-12-23'))).toBeLessThan(0);
    expect(indexOfTime([bar(at('15:30')), bar(at('09:00', '2026-12-28'))], '1m', at('09:00', '2026-12-25'))).toBe(1);
  });
  it('일봉에서 그린 점은 분봉에서 그날의 첫 봉에, 틱에서는 첫 체결에 붙는다', () => {
    expect(indexOfTime(bars, '1m', at('09:00'))).toBe(2);
    const ticks = [bar(at('15:30', '2026-12-23')), bar(at('09:00') + 3), bar(at('09:00') + 3.0001)];
    expect(indexOfTime(ticks, 'tick', at('09:00'))).toBe(1);
    expect(indexOfTime(ticks, 'tick', at('09:00') + 3.0001)).toBe(2);
  });
  it('아직 오지 않은 날은 밤과 주말을 빼고 센다', () => {
    // 12-23(수)이 마지막인 일봉에서 거래일 셋 뒤는 다음 월요일이다. 쉬는 날은 모르므로 24일과 25일도 센다
    const wednesday = [day('2026-12-22'), day('2026-12-23')];
    expect(timeAt(wednesday, '1d', 4)).toBe(at('09:00', '2026-12-28'));
    expect(indexOfTime(wednesday, '1d', at('09:00', '2026-12-28'))).toBe(4);
    // 같은 점을 60분봉에서 본다. 수요일 14시 뒤로 15시 하나와 이틀 치 14개가 있고, 그다음이 월요일 9시다
    expect(indexOfTime([bar(at('14:00', '2026-12-23'))], '60m', at('09:00', '2026-12-28'))).toBe(1 + 14 + 1);
  });
  it.each(['1w', '1mo', '1y', '60m', '240m'] as const)('%s 에서도 봉이 없는 곳의 번호와 시각을 서로 되돌릴 수 있다', (tf) => {
    const one = [day('2026-12-21')];
    for (let i = -30; i <= 30; i++) expect(indexOfTime(one, tf, timeAt(one, tf, i))).toBe(i);
  });
  it('월봉에서 앞뒤로 센 봉은 그달의 1일이다', () => {
    const december = [day('2026-12-01')];
    expect([-12, -1, 0, 1, 2].map((i) => timeAt(december, '1mo', i))).toEqual(
      ['2025-12-01', '2026-11-01', '2026-12-01', '2027-01-01', '2027-02-01'].map((d) => at('09:00', d)));
    expect(moveTime(december, '1mo', at('09:00', '2026-10-01'), -3)).toBe(at('09:00', '2026-07-01'));
  });
  it('틱에서는 최근 체결의 간격으로 어림한다', () => {
    // 전날 체결은 빼고, 오늘 것은 4초에 두 번이다
    const ticks = [bar(at('15:30', '2026-12-23')), bar(at('09:00')), bar(at('09:00') + 2), bar(at('09:00') + 4)];
    expect(timeAt(ticks, 'tick', 6)).toBe(at('09:00') + 10);
    expect(indexOfTime(ticks, 'tick', at('09:00') + 10)).toBe(6);
    expect(indexOfTime([bar(at('09:00'))], 'tick', at('09:00') - 5)).toBe(-5); // 하나뿐이면 1초로 본다
  });
});

/** 시각 1 이 10px, 가격 1 이 1px 인 화면 */
const project: Project = (a) => ({ x: a.t * 10, y: 500 - a.price });
const none = { width: 0, height: 13 };
const trend: Shape = { id: 't', kind: 'trend', a: { t: 10, price: 100 }, b: { t: 30, price: 300 } };
const rect: Shape = { id: 'r', kind: 'rect', a: { t: 10, price: 300 }, b: { t: 30, price: 100 } };

describe('맞닿음', () => {
  it('선분까지의 거리', () => {
    expect(distanceToSegment({ x: 5, y: 5 }, { x: 0, y: 0 }, { x: 10, y: 0 })).toBe(5);
    expect(distanceToSegment({ x: 13, y: 4 }, { x: 0, y: 0 }, { x: 10, y: 0 })).toBe(5); // 선분의 끝을 지나면 끝점까지
    expect(distanceToSegment({ x: 3, y: 4 }, { x: 0, y: 0 }, { x: 0, y: 0 })).toBe(5); // 길이가 0 이어도 된다
  });
  it('추세선은 끝점과 몸통을 나누어 잡는다', () => {
    expect(hitShape(trend, project, { x: 102, y: 398 }, none)).toBe('a');
    expect(hitShape(trend, project, { x: 298, y: 203 }, none)).toBe('b');
    expect(hitShape(trend, project, { x: 200, y: 305 }, none)).toBe('body');
    expect(hitShape(trend, project, { x: 200, y: 330 }, none)).toBeNull();
    expect(hitShape(trend, project, { x: 340, y: 160 }, none)).toBeNull(); // 늘인 자리에는 닿지 않는다
  });
  it('네모는 테두리에만 닿아서 안쪽의 봉을 끌 수 있다', () => {
    expect(hitShape(rect, project, { x: 200, y: 203 }, none)).toBe('body');
    expect(hitShape(rect, project, { x: 300, y: 300 }, none)).toBe('body');
    expect(hitShape(rect, project, { x: 200, y: 300 }, none)).toBeNull();
    expect(hitShape(rect, project, { x: 100, y: 200 }, none)).toBe('a');
  });
  it('가로선은 어디서든, 글자는 글자 위에서만 닿는다', () => {
    expect(hitShape({ id: 'h', kind: 'hline', a: { t: 10, price: 100 } }, project, { x: 900, y: 405 }, none)).toBe('body');
    const text: Shape = { id: 'x', kind: 'text', a: { t: 10, price: 100 }, text: '메모' };
    expect(hitShape(text, project, { x: 140, y: 400 }, { width: 60, height: 13 })).toBe('body');
    expect(hitShape(text, project, { x: 180, y: 400 }, { width: 60, height: 13 })).toBeNull();
  });
});

describe('옮기기', () => {
  const later = (t: number) => t + 5;
  it('끝점을 잡으면 그 점만, 몸통을 잡으면 모두 옮긴다', () => {
    expect(moveShape(trend, 'a', later, 10)).toMatchObject({ a: { t: 15, price: 110 }, b: { t: 30, price: 300 } });
    expect(moveShape(trend, 'b', later, -10)).toMatchObject({ a: { t: 10, price: 100 }, b: { t: 35, price: 290 } });
    expect(moveShape(rect, 'body', later, 10)).toMatchObject({ a: { t: 15, price: 310 }, b: { t: 35, price: 110 } });
  });
  it('가로선은 위아래로만 움직인다', () => {
    expect(moveShape({ id: 'h', kind: 'hline', a: { t: 10, price: 100 } }, 'body', later, 7)).toMatchObject({ a: { t: 10, price: 107 } });
  });
});

it('두 점 사이의 가격 차이, 퍼센트, 봉 수를 잰다. 밤에는 봉이 없으므로 세지 않는다', () => {
  const got = measured({ a: { t: at('15:30', '2026-12-23'), price: 160_000 }, b: { t: at('09:02'), price: 163_200 } }, bars, '1m');
  expect(got.price).toBe(3_200);
  expect(got.pct).toBeCloseTo(2, 9);
  expect(got.bars).toBe(3);
});

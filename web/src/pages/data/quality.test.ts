import { describe, expect, it } from 'vitest';
import { kstEpoch } from '../../format';
import { axisTo, busiest, bytes, delayTop, everyMinute, gapsIn, holesIn, minutesIn, settled, usualDelay, usualSlow, type Minute } from './quality';

const DAY = '2026-12-23';
const at = (time: string, rest: Partial<Minute> = {}): Minute =>
  ({ t: kstEpoch(DAY, time), trades: 10, peak_per_s: 2, delay_p50: 0.6, delay_p99: 1.2, ...rest });
/** from 부터 to 바로 앞까지 1분마다 체결이 있던 기록 */
function steady(from: string, to: string): Minute[] {
  const out: Minute[] = [];
  for (let t = kstEpoch(DAY, from); t < kstEpoch(DAY, to); t += 60) out.push({ ...at(from), t });
  return out;
}
const NIGHT = kstEpoch(DAY, '23:00');

describe('everyMinute', () => {
  it('체결이 없던 분은 건수 0, 지연은 모름으로 채운다', () => {
    const spots = everyMinute([at('08:49'), at('08:52', { trades: 7 })]);
    expect(spots.map((s) => [s.trades, s.median])).toEqual([[10, 0.6], [0, null], [0, null], [7, 0.6]]);
    expect(spots.every((s, i) => s.t === spots[0]!.t + i * 60)).toBe(true);
  });
});

describe('holesIn', () => {
  const gap = (from: string, to: string): [number, number] => [kstEpoch(DAY, from), kstEpoch(DAY, to)];
  it('원래 거래가 없는 시간은 빈 것으로 세지 않는다', () => {
    expect(holesIn({ gaps: [gap('08:50', '09:00'), gap('15:20', '15:30'), gap('15:31', '15:40')] }, DAY)).toEqual([]);
    expect(holesIn({ gaps: [gap('08:52', '09:00')] }, DAY)).toEqual([]);
  });
  it('그 밖의 시간이 조금이라도 비었으면 센다', () => {
    expect(holesIn({ gaps: [gap('08:48', '09:00'), gap('10:12', '10:15')] }, DAY)).toEqual([
      { from: kstEpoch(DAY, '08:48'), to: kstEpoch(DAY, '09:00') }, { from: kstEpoch(DAY, '10:12'), to: kstEpoch(DAY, '10:15') },
    ]);
  });
});

describe('gapsIn', () => {
  it('정규장이 꽉 찼으면 비지 않았다. 08:50~09:00 과 15:20 뒤는 보지 않는다', () => {
    expect(gapsIn([...steady('08:00', '08:50'), ...steady('09:00', '15:20')], DAY, NIGHT)).toEqual([]);
  });
  it('이어진 빈 분을 하나로 묶고, 늦게 켜거나 일찍 끈 것도 센다', () => {
    const gaps = gapsIn([...steady('09:30', '11:00'), ...steady('11:02', '15:10')], DAY, NIGHT);
    expect(gaps).toEqual([
      { from: kstEpoch(DAY, '09:00'), to: kstEpoch(DAY, '09:30') },
      { from: kstEpoch(DAY, '11:00'), to: kstEpoch(DAY, '11:02') },
      { from: kstEpoch(DAY, '15:10'), to: kstEpoch(DAY, '15:20') },
    ]);
    expect(minutesIn(gaps)).toBe(42);
  });
  it('오늘을 볼 때는 아직 오지 않은 시간과 막 끝난 분을 빼고 센다', () => {
    const now = kstEpoch(DAY, '10:05') + 30;
    expect(gapsIn(steady('09:00', '10:04'), DAY, now)).toEqual([]);
    expect(minutesIn(gapsIn(steady('09:00', '10:00'), DAY, now))).toBe(4);
  });
});

it('오늘을 볼 때 아직 다 모이지 않은 분은 그리지 않는다', () => {
  const now = kstEpoch(DAY, '10:05') + 30;
  expect(settled(steady('10:00', '10:06'), now).at(-1)?.t).toBe(kstEpoch(DAY, '10:03'));
  expect(settled(steady('10:00', '10:06'), NIGHT)).toHaveLength(6);
});

describe('하루를 줄인 값', () => {
  it('보통 걸린 시간은 체결이 많은 분을 무겁게 친다', () => {
    expect(usualDelay([at('09:00', { trades: 300, delay_p50: 1 }), at('09:01', { trades: 100, delay_p50: 0.2 })])).toBeCloseTo(0.8);
    expect(usualDelay([])).toBeNull();
  });
  it('느린 1%는 몇 분만 크게 늦어도 흔들리지 않는다', () => {
    expect(usualSlow([at('09:00'), at('09:01', { delay_p99: 82.9 }), at('09:02', { delay_p99: 1.1 })])).toBe(1.2);
    expect(usualSlow([])).toBeNull();
  });
  it('가장 바쁜 1초가 있던 분을 찾는다', () => {
    expect(busiest([at('09:01'), at('09:00', { peak_per_s: 186 }), at('09:02', { peak_per_s: 40 })])?.t).toBe(kstEpoch(DAY, '09:00'));
    expect(busiest([])).toBeNull();
  });
});

describe('축', () => {
  it('가장 큰 값이 들어가는 깔끔한 수로 맞춘다', () => {
    expect(axisTo(8_031, 4)).toEqual({ top: 10_000, step: 5_000 });
    expect(axisTo(186, 3)).toEqual({ top: 200, step: 100 });
    expect(axisTo(3, 3)).toEqual({ top: 3, step: 1 });
  });
  it('몇십 초 늦은 분이 있어도 지연 그래프의 높이는 보통 값에 맞춘다', () => {
    const minutes = [...steady('09:00', '09:09'), at('09:09', { delay_p99: 83.2 })];
    expect(delayTop(minutes, 2)).toBe(3);
    expect(delayTop(minutes.map((m) => ({ ...m, delay_p99: m.delay_p99 * 5 })), 2)).toBeCloseTo(12);
  });
  it('중간값은 언제나 들어간다', () => {
    expect(delayTop([at('09:00', { delay_p50: 9 }), at('09:01'), at('09:02')], 2)).toBeCloseTo(9.9);
  });
});

it('파일 크기', () => {
  expect([0, 999, 11_244, 79_012_737, 226_000_281, 1_500_000_000].map(bytes)).toEqual(['0B', '999B', '11.2KB', '79.0MB', '226MB', '1.5GB']);
});

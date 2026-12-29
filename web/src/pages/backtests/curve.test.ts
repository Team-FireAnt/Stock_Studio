import { describe, expect, it } from 'vitest';
import type { Epoch, Trade } from '../../api/types';
import { kstEpoch } from '../../format';
import { everyFive } from '../../api/backtestResult';
import { axisOf, byDay, fallLine, fallText, heightAt, lastBy, lineOf, marksOf, nearest, pointsOf } from './curve';

const at = (day: string, time: string) => kstEpoch(day, time);
const FRI = '2026-11-27';
const MON = '2026-11-30';

// 금요일 12시쯤 사서 주말을 지나 월요일 11시쯤 판 가상의 실행. 시작 금액은 1,000만 원이다
const equity: [Epoch, number][] = [
  [at(FRI, '09:00'), 10_000_000],
  [at(FRI, '12:05'), 10_100_000],
  [at(FRI, '12:10'), 10_200_000],
  [at(FRI, '15:30'), 9_996_000],
  [at(MON, '09:00'), 10_050_000],
  [at(MON, '10:55'), 10_300_000],
];
const index: [Epoch, number][] = equity.map(([t], i) => [t, i / 10]);
const axis = axisOf(equity);
const points = pointsOf({ equity, index }, 10_000_000, axis);

describe('가로축', () => {
  it('주말을 건너뛰고 거래일을 같은 폭으로 놓는다', () => {
    expect(axis.opens).toEqual([at(FRI, '08:00'), at(MON, '08:00')]);
    expect(axis.at(at(FRI, '08:00'))).toBe(0);
    expect(axis.at(at(FRI, '14:00'))).toBe(0.5); // 12시간의 한가운데
    expect(axis.at(at(FRI, '20:00'))).toBe(1);
    expect(axis.at(at(MON, '08:00'))).toBe(1);
    expect(axis.end).toBeCloseTo(1 + 175 / 720);
  });
  it('프리마켓과 애프터마켓의 때도 제자리에 놓는다', () => {
    expect(axis.at(at(FRI, '08:30'))).toBeCloseTo(30 / 720);
    expect(axis.at(at(FRI, '15:30'))).toBeCloseTo(450 / 720);
    expect(axis.at(at(FRI, '19:00'))).toBeCloseTo(660 / 720);
  });
  it('기간이 다른 두 실행을 한 축에 놓는다', () => {
    const both = axisOf([[at(MON, '09:00'), 1]], [[at(FRI, '09:00'), 1], [at(FRI, '15:30'), 1]]);
    expect(both.opens).toHaveLength(2);
    expect(both.at(at(MON, '08:00'))).toBe(1);
  });
  it('기록이 장이 열린 때 하나뿐이어도 길이가 있다', () => {
    expect(axisOf([[at(MON, '08:00'), 1]]).end).toBeCloseTo(5 / 720); // 기록 한 번의 간격인 5분
  });
});

describe('평가 금액', () => {
  it('수익률은 시작 금액과, 낙폭은 그때까지의 가장 높은 금액과 견준다', () => {
    expect(points.map((p) => Number(p.pct.toFixed(4)))).toEqual([0, 1, 2, -0.04, 0.5, 3]);
    // 9,996,000 / 10,200,000 = 0.98, 10,050,000 / 10,200,000 = 0.98529…
    expect(points.map((p) => Number(p.fall.toFixed(4)))).toEqual([0, 0, 0, -2, -1.4706, 0]);
  });
  it('1분마다 온 기록은 5분마다 하나씩, 그 5분의 마지막 값만 남긴다', () => {
    const minute = (m: number) => at(FRI, '09:00') + m * 60;
    const rows: [number, number][] = [1, 2, 3, 4, 5, 6, 7, 12].map((m) => [minute(m), m]);
    expect(everyFive(rows)).toEqual([[minute(5), 5], [minute(7), 7], [minute(12), 12]]);
  });
  it('처음부터 잃기만 하면 시작 금액이 가장 높은 때다', () => {
    const down = pointsOf({ equity: [[at(FRI, '09:00'), 9_900_000]], index: [] }, 10_000_000, axis);
    expect(down[0]!.fall).toBeCloseTo(-1);
    expect(down[0]!.index).toBeNull();
  });
  it('코스피만 적힌 때의 평가 금액은 바로 앞의 것과 같다', () => {
    const lunch = at(FRI, '12:15');
    const more = pointsOf({ equity, index: [...index, [lunch, 0.7]] }, 10_000_000, axis);
    expect(more).toHaveLength(7);
    expect(more[3]).toMatchObject({ t: lunch, value: 10_200_000, index: 0.7, fall: 0 });
  });
  it('코스피는 5분마다 있어서, 종목이 없던 동안 평가 금액의 선은 평평하다', () => {
    const every = ['09:00', '09:05', '09:10', '09:15'].map((time): [Epoch, number] => [at(FRI, time), 0.1]);
    const held = pointsOf({ equity: [equity[0]!, [at(FRI, '09:15'), 10_100_000]], index: every }, 10_000_000, axis);
    expect(lineOf(held, (p) => p.pct).map(([, v]) => Number(v.toFixed(4)))).toEqual([0, 0, 0, 1]);
  });
  it('코스피를 모르는 때는 건너뛰고 잇는다', () => {
    const some = pointsOf({ equity, index: [index[0]!, index[2]!] }, 10_000_000, axis);
    expect(lineOf(some, (p) => p.index)).toEqual([[points[0]!.x, 0], [points[2]!.x, 0.2]]);
  });
  it('선 위의 높이는 앞뒤 점 사이에서, 선 밖에서는 가까운 끝에서 읽는다', () => {
    const line = lineOf(points, (p) => p.pct);
    expect(heightAt(line, (points[1]!.x + points[2]!.x) / 2)).toBeCloseTo(1.5);
    expect(heightAt(line, -1)).toBeCloseTo(0);
    expect(heightAt(line, 9)).toBeCloseTo(3);
  });
  it('가리킨 자리나 시각의 기록을 찾는다', () => {
    expect(nearest(points, 0.33)).toBe(1);
    expect(nearest(points, 99)).toBe(5);
    expect(lastBy(points, at(FRI, '12:09'))?.value).toBe(10_100_000);
    expect(lastBy(points, at(FRI, '08:59'))).toBeNull();
  });
});

const trade = (no: number, buy: Epoch, sell: Epoch | null) => ({ no, buy_t: buy, sell_t: sell }) as Trade;

describe('최대 낙폭', () => {
  const curve = lineOf(points, (p) => p.fall);

  it('서버가 잰 가장 깊은 때를 낙폭의 선에 끼워 넣는다. 곡선의 5분 사이에 있어서 곡선만 보면 다른 날로 보인다', () => {
    const t = at(MON, '09:37');
    const line = fallLine(points, axis, { mdd_pct: -2.4, mdd_t: t });
    expect(line).toHaveLength(curve.length + 1);
    expect(line[5]).toEqual([axis.at(t), -2.4]);
    expect(line.toSpliced(5, 1)).toEqual(curve);
    expect(Math.min(...line.map(([, v]) => v))).toBe(-2.4);
  });
  it('마지막 기록 뒤나 기록과 같은 때여도 시각의 순서대로 놓인다', () => {
    const line = (t: Epoch) => fallLine(points, axis, { mdd_pct: -3, mdd_t: t });
    expect(line(at(MON, '10:58')).at(-1)).toEqual([axis.end, -3]); // 그림 밖으로 나가지 않는다
    expect(line(at(MON, '09:00')).map(([, v]) => v).slice(3, 6)).toEqual([curve[3]![1], -3, curve[4]![1]]);
  });
  it('시각을 모르거나 내려온 적이 없으면 곡선 그대로다', () => {
    for (const fall of [{ mdd_pct: -2, mdd_t: null }, { mdd_pct: 0, mdd_t: null }]) {
      expect(fallLine(points, axis, fall)).toEqual(curve);
    }
  });
  it('날짜는 서버가 준 시각으로 말하고, 모르면 말하지 않는다', () => {
    expect(fallText({ mdd_pct: -0.4428, mdd_t: at('2026-12-07', '10:06') })).toBe('12-07에 가장 많이 내렸어요');
    expect(fallText({ mdd_pct: 0, mdd_t: null })).toBe('내려온 적이 없어요');
    expect(fallText({ mdd_pct: -0.05, mdd_t: null })).toBe(''); // 이 시각을 적기 전에 돌린 백테스트
  });
});

describe('사고판 자리', () => {
  const trades = [
    trade(1, at(FRI, '10:00'), at(FRI, '10:04')),
    trade(2, at(FRI, '10:02'), at(FRI, '12:00')),
    trade(3, at(MON, '09:30'), null),
  ];
  it('가까운 것끼리 모으고, 팔지 않은 거래는 판 표시가 없다', () => {
    const marks = marksOf(trades, axis, 10 / 720);
    expect(marks.map((m) => [m.side, m.trades.map((t) => t.no)])).toEqual([
      ['buy', [1, 2]], ['buy', [3]], ['sell', [1]], ['sell', [2]],
    ]);
    expect(marks[0]!.x).toBeCloseTo(120 / 720);
  });
  it('날짜별로 그날의 손익과 산 횟수를 센다', () => {
    const rows = byDay(points, trades, 10_000_000, axis);
    expect(rows.map((r) => [r.value, r.gain, r.bought, r.index])).toEqual([
      [9_996_000, -4_000, 2, 0.3],
      [10_300_000, 304_000, 1, 0.5],
    ]);
  });
});

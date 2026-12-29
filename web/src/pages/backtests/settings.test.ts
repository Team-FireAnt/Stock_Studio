import { describe, expect, it } from 'vitest';
import type { Strategy } from '../../api/types';
import { daysIn, firstSettings, quickOf, quickRange, quicksFor, requestOf, settingsOf, troubleOf, weekdaysIn } from './settings';

const DAYS = ['12-10', '12-11', '12-14', '12-15', '12-16', '12-17', '12-18'].map((d) => `2026-${d}`);
const strategy = (id: number, over: Partial<Strategy> = {}) =>
  ({ id, name: `전략 ${id}`, ok: true, errors: 0, chart_only: false, ...over }) as Strategy;
const good = { strategy: 4, from: DAYS[0]!, to: DAYS[6]!, cash: 10_000_000, fee: 0.015, tax: 0.2, symbols: ['005930'], leader: null };

describe('기간', () => {
  it('저장된 거래일만 센다', () => {
    expect(quickRange(DAYS, '5')).toEqual({ from: '2026-12-14', to: '2026-12-18' });
    expect(daysIn(DAYS, { from: '2026-12-11', to: '2026-12-15' })).toBe(3); // 주말은 저장된 날이 아니다
  });
  it('저장된 날이 그만큼 있는 빠른 버튼만 보여 준다', () => {
    const shown = (count: number) => quicksFor(Array.from({ length: count }, (_, i) => DAYS[i % DAYS.length]!)).map(({ value }) => value);
    expect(shown(7)).toEqual(['5']);
    expect(shown(30)).toEqual(['5', '10', '20']);
    expect(shown(4)).toEqual([]);
  });
  it('고른 기간이 빠른 버튼과 같은지 안다', () => {
    expect(quickOf(DAYS, { from: '2026-12-14', to: '2026-12-18' })).toBe('5');
    expect(quickOf(DAYS, { from: '2026-12-11', to: '2026-12-18' })).toBeUndefined();
    expect(quickOf(DAYS, quickRange(DAYS, '10'))).toBeUndefined(); // 저장된 날이 7일뿐이면 최근 10일은 없다
  });
});

describe('처음 설정', () => {
  const list = [strategy(1, { chart_only: true }), strategy(2, { ok: false, errors: 2 }), strategy(3), strategy(4)];
  it('돌릴 수 있는 첫 전략을 고른다', () => {
    // 종목은 아직 고르지 않았고, 기간은 최근 5일이다
    expect(firstSettings(list, DAYS, null)).toEqual({ ...good, strategy: 3, symbols: [], from: '2026-12-14' });
  });
  it('고르고 온 전략이 있으면 돌릴 수 없는 것이라도 그것을 보여 준다', () => {
    expect(firstSettings(list, DAYS, 1).strategy).toBe(1);
    expect(firstSettings(list, DAYS, 99).strategy).toBe(3); // 이미 지운 전략
  });
  it('전략도 시세도 없으면 비워 둔다', () => {
    expect(firstSettings([], [], null)).toMatchObject({ strategy: null, from: '', to: '' });
  });
});

describe('돌리기 전 검사', () => {
  it('문제가 없으면 비어 있다', () => {
    expect(troubleOf(good, strategy(4))).toEqual({});
  });
  it('돌릴 수 없는 전략을 막는다', () => {
    expect(troubleOf(good, undefined).strategy).toContain('골라');
    expect(troubleOf(good, strategy(4, { chart_only: true })).strategy).toContain('사고파는 규칙');
    expect(troubleOf(good, strategy(4, { ok: false, errors: 3 })).strategy).toContain('3곳');
  });
  it('금액과 수수료의 범위는 서버와 같다', () => {
    expect(troubleOf({ ...good, cash: 100_000, fee: 0 }, strategy(4))).toEqual({});
    expect(troubleOf({ ...good, cash: 99_999 }, strategy(4))).toHaveProperty('cash');
    expect(Object.keys(troubleOf({ ...good, cash: null, fee: 1.01 }, strategy(4)))).toEqual(['cash', 'fee']);
  });
  it('사고팔 종목은 하나 이상 스무 개까지 고른다', () => {
    expect(troubleOf({ ...good, symbols: [] }, strategy(4))).toHaveProperty('symbols');
    const many = Array.from({ length: 21 }, (_, i) => String(100000 + i));
    expect(troubleOf({ ...good, symbols: many }, strategy(4)).symbols).toContain('20개');
    expect(troubleOf({ ...good, symbols: many.slice(0, 20) }, strategy(4))).toEqual({});
  });
  it('기준 종목을 쓰는 전략이면 기준 종목을 골라야 한다', () => {
    expect(troubleOf(good, strategy(4), true)).toHaveProperty('leader');
    expect(troubleOf({ ...good, leader: '000660' }, strategy(4), true)).toEqual({});
  });
  it('기간의 길이는 막지 않는다', () => {
    const twenty = Array.from({ length: 20 }, (_, i) => String(100000 + i));
    expect(troubleOf({ ...good, symbols: twenty, from: '2026-01-02', to: '2026-12-24' }, strategy(4))).toEqual({});
  });
  it('12월 28일부터의 종목 수 × 평일 수가 60을 넘으면 막는다', () => {
    expect(weekdaysIn(good)).toBe(0); // 12-10 ~ 12-18 은 저장된 봉을 읽는 날이다
    expect(weekdaysIn(good, good.from)).toBe(7); // 12-10(목) ~ 12-18(금), 주말은 뺀다
    const late = { ...good, from: '2026-01-02', to: '2027-01-06' }; // 12-28(월) ~ 01-06(수) 의 평일은 8일
    expect(weekdaysIn(late)).toBe(8);
    const eight = Array.from({ length: 8 }, (_, i) => String(100000 + i));
    expect(troubleOf({ ...late, symbols: eight }, strategy(4)).from).toContain('64');
    expect(troubleOf({ ...late, symbols: eight.slice(0, 7) }, strategy(4))).toEqual({});
  });
});

it('보낸 설정을 그대로 되돌려 채운다', () => {
  const picked = { ...good, symbols: ['005930', '042700'], leader: '000660' };
  expect(requestOf(picked, true)).toEqual({
    strategy_id: 4, symbols: ['005930', '042700'], leader: '000660',
    from: '2026-12-10', to: '2026-12-18', cash: 10_000_000, fee_pct: 0.015, tax_pct: 0.2,
  });
  expect(settingsOf(requestOf(picked, true))).toEqual(picked);
  expect(requestOf(picked, false).leader).toBeNull(); // 기준 종목을 쓰지 않는 전략에는 보내지 않는다
});

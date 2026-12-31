import { describe, expect, it } from 'vitest';
import { emptyResult } from '../../api/liveStrategy';
import { epochOf } from '../../api/market';
import type { TeamFill } from '../../api/strategyResult';
import type { LiveEntry } from '../../state/liveStrategies';
import { isStalled, lightOfBoard, lightOfLive, liveViewOf, noteOf, STALL_S } from './liveView';

const at = (minute: number) => `2026-12-29T10:${String(minute).padStart(2, '0')}:00+09:00`;
const fill = (minute: number, side: 'buy' | 'sell', price: number, more: Partial<TeamFill> = {}): TeamFill => ({
  code: '042700', bar_close_time: at(minute), side, shares: 10, price, reason: 'strategy', fee: 15, tax: side === 'sell' ? 200 : 0,
  profit: null, ordered_at: at(minute - 1), conditions: [], ...more,
});
const REQUEST = { source: 'buy(10주)', codes: ['042700', '095610'], leader: null, cash: 1_000_000, fee_pct: 0.015, tax_pct: 0.2 };
const nameOf = (code: string) => ({ '042700': '한미반도체', '095610': '테스' })[code] ?? code;
const entry = (patch: Partial<LiveEntry> = {}): LiveEntry => ({
  id: 's1', kind: 'trade', state: 'on', started: epochOf(at(0)), errors: [], request: REQUEST, owner: null,
  next: 0, pending: [], result: { ...emptyResult(), interval: '1m' }, read: true, gone: false, error: null, ...patch,
});

describe('켜 둔 전략을 화면의 모양으로', () => {
  it('아직 끝난 봉이 없으면 금액과 손익은 비어 있다. 지어내지 않는다', () => {
    const view = liveViewOf(entry(), nameOf);
    expect([view.value, view.pnl, view.pnl_pct, view.sold_pct, view.trade_count]).toEqual([null, null, null, null, null]);
    expect([view.orders, view.pending, view.trades, view.holdings, view.equity, view.signals]).toEqual([[], [], [], [], [], []]);
  });

  it('평가 금액의 마지막 값을 처음 가진 돈과 견준다', () => {
    const equity = [{ bar_close_time: at(1), value: 1_000_000 }, { bar_close_time: at(2), value: 1_012_000 }];
    const view = liveViewOf(entry({ result: { ...emptyResult(), interval: '1m', equity, return_pct: 3.1, trade_count: 2 } }), nameOf);
    expect([view.value, view.pnl, view.sold_pct, view.trade_count]).toEqual([1_012_000, 12_000, 3.1, 2]);
    expect(view.pnl_pct).toBeCloseTo(1.2);
    expect(view.equity[0]).toEqual([epochOf(at(0)), 1_000_000]); // 봉이 시작한 시각에 놓는다
  });

  it('사서 판 것은 거래로, 팔지 않은 것은 보유로 나눈다', () => {
    const fills = [
      fill(1, 'buy', 1_000), fill(3, 'sell', 1_100, { profit: 770 }),
      fill(4, 'buy', 2_000, { code: '095610' }), fill(5, 'buy', 3_000, { code: '095610' }),
    ];
    const view = liveViewOf(entry({ result: { ...emptyResult(), interval: '1m', fills } }), nameOf);
    expect(view.trades.map((t) => [t.name, t.buy_price, t.sell_price, t.pnl])).toEqual([['한미반도체', 1_000, 1_100, 770]]);
    expect(view.holdings).toEqual([{ symbol: '095610', name: '테스', quantity: 20, avg_price: 2_500, since: epochOf(at(3)) }]);
    expect(view.orders).toHaveLength(4);
    expect(view.fees).toBe(15 * 4 + 200);
  });

  it('기다리는 주문과 알림에 종목 이름을 붙인다. 알림은 최신이 앞이다', () => {
    const signals = [{ code: '042700', bar_close_time: at(1), name: '돌파' }, { code: '095610', bar_close_time: at(2), name: '급등' }];
    const view = liveViewOf(entry({
      pending: [{ code: '095610', side: 'buy', shares: 3 }, { code: '042700', side: 'sell', shares: 10, signal_price: 1_050 }],
      result: { ...emptyResult(), interval: '1m', signals },
    }), nameOf);
    expect(view.pending).toEqual([
      { symbol: '095610', name: '테스', side: 'buy', quantity: 3, signal_price: null },
      { symbol: '042700', name: '한미반도체', side: 'sell', quantity: 10, signal_price: 1_050 },
    ]);
    expect(view.signals.map((s) => [s.name, s.text, s.t])).toEqual([['테스', '급등', epochOf(at(2))], ['한미반도체', '돌파', epochOf(at(1))]]);
  });
});

describe('등과 상태의 말', () => {
  it('켜 둔 것 하나의 등', () => {
    expect(lightOfLive(entry())).toEqual({ look: 'on', word: '켜짐' });
    expect(lightOfLive(entry({ state: 'off' }))).toEqual({ look: 'off', word: '꺼짐' });
    expect(lightOfLive(entry({ state: 'error' }))).toEqual({ look: 'hold', word: '멈춤' });
    expect(lightOfLive(entry({ state: 'off', gone: true }))).toEqual({ look: 'off', word: '사라짐' });
    expect(lightOfLive(entry(), '끄는 중')).toEqual({ look: 'none', word: '끄는 중' });
  });

  it('상단의 등은 켜져 있는 것을 세고, 읽기 전에는 꺼져 있다고 하지 않는다', () => {
    expect(lightOfBoard({ entries: null, error: null }, false).word).toBe('확인 중');
    expect(lightOfBoard({ entries: null, error: { message: '연결하지 못했어요' } as never }, false).word).toBe('확인 못 함');
    expect(lightOfBoard({ entries: null, error: { message: '아직 연결되지 않았어요' } as never }, true)).toEqual({ look: 'off', word: '꺼짐' });
    expect(lightOfBoard({ entries: [], error: null }, false)).toEqual({ look: 'off', word: '꺼짐' });
    expect(lightOfBoard({ entries: [entry(), entry({ kind: 'chart' })], error: null }, false)).toEqual({ look: 'on', word: '2개 켜짐' });
    expect(lightOfBoard({ entries: [entry({ state: 'error' }), entry({ state: 'off' })], error: null }, false)).toEqual({ look: 'hold', word: '멈춤' });
    expect(lightOfBoard({ entries: [entry({ state: 'off', gone: true })], error: null }, false).word).toBe('꺼짐');
  });

  it('멈춘 까닭과 사라진 까닭을 적는다', () => {
    expect(noteOf(entry({ state: 'error', errors: [{ line: null, column: null, type: 'E_RUN', message: '봉이 잘못됐어요' }] }))).toBe('돌다가 멈췄어요. 봉이 잘못됐어요');
    expect(noteOf(entry({ state: 'off', gone: true }))).toContain('다시 켜 주세요');
    expect(noteOf(entry({ kind: 'chart' }))).toContain('차트 표시와 알림만');
  });
});

describe('시세가 오지 않아 멈췄는지', () => {
  const judged = epochOf(at(30));

  it('마지막으로 판단한 봉이 끝나고 한참 지나도 새 봉이 없으면 멈춘 것이다', () => {
    expect(isStalled(true, judged, judged + 60)).toBe(false);
    expect(isStalled(true, judged, judged + STALL_S)).toBe(false);
    expect(isStalled(true, judged, judged + STALL_S + 1)).toBe(true);
  });

  it('꺼 둔 전략과 아직 판단한 봉이 없는 전략은 멈췄다고 하지 않는다', () => {
    expect(isStalled(false, judged, judged + 10_000)).toBe(false);
    expect(isStalled(true, null, judged + 10_000)).toBe(false);
  });
});

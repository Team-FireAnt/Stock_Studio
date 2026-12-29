import { describe, expect, it } from 'vitest';
import { backtestResultOf, summaryOf, tradesOf } from './backtestResult';
import type { TeamFill, TeamResult } from './strategyResult';

const at = (hm: string) => `2026-12-24T${hm}:00+09:00`;
const fill = (code: string, hm: string, side: 'buy' | 'sell', shares: number, price: number, over: Partial<TeamFill> = {}): TeamFill => ({
  code, bar_close_time: at(hm), ordered_at: at(hm), side, shares, price, reason: 'strategy', fee: 0, tax: 0,
  profit: null, conditions: [], ...over,
});
const nameOf = (code: string) => `${code} 이름`;

describe('체결을 거래로 묶기', () => {
  it('판 것 하나가 거래 하나이고, 산 가격은 그때까지의 평균이다', () => {
    const trades = tradesOf([
      fill('A', '09:01', 'buy', 5, 100, { fee: 5 }), fill('A', '09:03', 'buy', 5, 120, { fee: 5 }),
      fill('A', '09:05', 'sell', 4, 130, { fee: 2, tax: 1, profit: 73 }),
      fill('A', '09:07', 'sell', 6, 100, { reason: 'stop_loss', profit: -66 }),
    ], 1, nameOf, new Map());
    expect(trades.map((t) => [t.no, t.quantity, t.buy_price, t.sell_price, t.exit, t.pnl])).toEqual([
      [1, 4, 110, 130, 'sell', 73], [2, 6, 110, 100, 'stop_loss', -66],
    ]);
    expect(trades[0]).toMatchObject({ symbol: 'A', name: 'A 이름', cost: 2 + 1 + 4 }); // 살 때 낸 수수료 10원의 4/10
    expect(trades[0]!.pnl_pct).toBeCloseTo((73 / 440) * 100);
    expect(trades[0]!.sell_t! - trades[0]!.buy_t).toBe(4 * 60); // 처음 산 봉부터
  });

  it('끝까지 팔지 않은 주식은 종목마다 보유 중인 거래 하나가 되고, 마지막 종가로 손익을 센다', () => {
    const fills = [fill('A', '09:01', 'buy', 2, 100), fill('B', '09:02', 'buy', 1, 50, { fee: 1 })];
    const trades = tradesOf(fills, 1, nameOf, new Map([['A', 110]]));
    expect(trades.map((t) => [t.symbol, t.exit, t.sell_t, t.pnl])).toEqual([['A', 'open', null, 20], ['B', 'open', null, 0]]);
  });

  it('다 판 뒤에 다시 사면 산 때를 새로 센다', () => {
    const trades = tradesOf([
      fill('A', '09:01', 'buy', 1, 100), fill('A', '09:02', 'sell', 1, 101, { profit: 1 }),
      fill('A', '09:10', 'buy', 1, 200), fill('A', '09:11', 'sell', 1, 190, { profit: -10 }),
    ], 1, nameOf, new Map());
    expect(trades.map((t) => t.buy_price)).toEqual([100, 200]);
    expect(trades[1]!.buy_t - trades[0]!.buy_t).toBe(9 * 60);
  });
});

it('계좌 수익률과 낙폭은 평가 금액으로, 이긴 비율은 판 거래로 센다', () => {
  const fills = [
    fill('A', '09:01', 'buy', 1, 100, { fee: 1 }), fill('A', '09:02', 'sell', 1, 120, { fee: 1, tax: 2, profit: 16 }),
    fill('A', '09:03', 'buy', 1, 100), fill('A', '09:04', 'sell', 1, 92, { profit: -8 }),
  ];
  const trades = tradesOf(fills, 1, nameOf, new Map());
  const equity: [number, number][] = [[0, 1_000], [60, 1_100], [120, 990], [180, 1_008]];
  const unfilled = [{ bar_close_time: at('09:09'), ordered_at: at('09:08'), side: 'buy' as const, shares: 1, reason: 'no_cash' as const, conditions: [] }];
  const s = summaryOf(equity, trades, { fills, unfilled }, 1_000);
  expect(s).toMatchObject({ pnl: 8, trades: 2, wins: 1, win_rate_pct: 50, mdd_t: 120, profit_factor: 2, fees: 2, taxes: 2, blocked: 1, days: 1 });
  expect(s.return_pct).toBeCloseTo(0.8);
  expect(s.mdd_pct).toBeCloseTo(-10);
});

it('결과 하나를 백테스트 화면의 모양으로 바꾼다', () => {
  const result = {
    ok: true, code: null, interval: '1m', return_pct: null, trade_count: 0, plots: [], markers: [], signals: [], errors: [],
    fills: [fill('000660', '09:02', 'buy', 1, 100)],
    unfilled: [{ code: '042700', bar_close_time: at('09:03'), ordered_at: at('09:02'), side: 'buy', shares: 9, reason: 'no_cash', conditions: [] }],
    equity: [{ bar_close_time: at('09:01'), value: 1_000 }, { bar_close_time: at('09:02'), value: 1_005 }],
  } satisfies TeamResult;
  const stock = (symbol: string, name: string) => ({ symbol, name, market: 'KOSPI' as const });
  const made = backtestResultOf(result, {
    cash: 1_000, interval: 1, stocks: [stock('000660', 'SK하이닉스'), stock('042700', '한미반도체')], leader: stock('005930', '삼성전자'),
    lastClose: new Map([['000660', 105]]), elapsedMs: 12,
  });
  expect(made.equity.map(([, value]) => value)).toEqual([1_000, 1_005]);
  expect(made.equity[1]![0] - made.equity[0]![0]).toBe(60);
  expect(made.symbols.map((s) => `${s.name}:${s.role}`)).toEqual(['SK하이닉스:trade', '한미반도체:trade', '삼성전자:watch']);
  expect(made.orders.map((o) => [o.name, o.status, o.note])).toEqual([
    ['SK하이닉스', 'filled', ''], ['한미반도체', 'rejected', '돈이 모자라서 사지 못했어요'],
  ]);
  expect(made.trades).toMatchObject([{ name: 'SK하이닉스', exit: 'open', pnl: 5 }]);
  expect(made.summary).toMatchObject({ pnl: 5, trades: 0, win_rate_pct: null, blocked: 1 });
});

it('자산 곡선은 5분마다 하나씩만 담고, 낙폭은 줄이기 전의 곡선으로 센다', () => {
  const minute = (n: number) => `2026-12-24T09:${String(n).padStart(2, '0')}:00+09:00`;
  const values = [1_000, 1_010, 900, 1_020, 1_030, 1_040, 1_050, 1_060, 1_070, 1_080, 1_090, 1_100];
  const result = {
    ok: true, code: null, interval: '1m', return_pct: null, trade_count: 0, plots: [], markers: [], signals: [], errors: [],
    fills: [], unfilled: [], equity: values.map((value, i) => ({ bar_close_time: minute(i + 1), value })),
  } satisfies TeamResult;
  const made = backtestResultOf(result, { cash: 1_000, interval: 1, stocks: [], leader: null, lastClose: new Map(), elapsedMs: 0 });
  // 봉이 시작한 시각으로 09:00, 09:05, 09:10, 그리고 마지막 기록인 09:11 이 남는다
  expect(made.equity.map(([, value]) => value)).toEqual([1_000, 1_040, 1_090, 1_100]);
  // 가장 깊이 내린 900 은 남은 점에 없지만 낙폭에는 들어 있다
  expect(made.summary.mdd_pct).toBeCloseTo((900 / 1_010 - 1) * 100);
  expect(made.watch_hits.bars).toBe(12);
});

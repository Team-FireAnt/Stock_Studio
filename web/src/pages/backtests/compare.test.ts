import { describe, expect, it } from 'vitest';
import type { BacktestRequest, BacktestRow, BacktestSummary } from '../../api/types';
import { changedSettings, gapOf, MEASURES, rivalsOf } from './compare';

const summary = (over: Partial<BacktestSummary>): BacktestSummary => ({
  return_pct: 2.23, pnl: 223_088, trades: 13, wins: 8, win_rate_pct: 61.5385, mdd_pct: -0.4045, mdd_t: null,
  avg_win_pct: 2.7, avg_loss_pct: -1.7, profit_factor: 2.4, fees: 6_728, taxes: 43_508, slippage_pct: 0.02, days: 22,
  blocked: 0, ...over,
});
const gaps = (now: BacktestSummary, before: BacktestSummary) =>
  Object.fromEntries(MEASURES.map((m) => [m.label, gapOf(m, now, before)]));

describe('두 실행의 차이', () => {
  it('이번에서 이전을 뺀다', () => {
    const now = summary({});
    const before = summary({
      return_pct: 1.5, pnl: 150_000, trades: 20, win_rate_pct: 50, mdd_pct: -1.2, profit_factor: 1.9,
      fees: 10_000, taxes: 60_000, blocked: 3,
    });
    expect(gaps(now, before)).toEqual({
      수익률: '+0.73%p', 손익: '+73,088원', '최대 낙폭': '+0.80%p', '끝난 거래': '−7번', '이긴 비율': '+11.5%p',
      손익비: '+0.50', '수수료와 세금': '−19,764원', '막힌 매수': '−3번',
    });
  });
  it('차이가 없으면 0 이고, 한쪽을 모르면 견주지 않는다', () => {
    const none = summary({ trades: 0, win_rate_pct: null, profit_factor: null });
    expect(gaps(summary({}), summary({}))).toMatchObject({ 수익률: '0.00%p', '끝난 거래': '0번', 손익비: '0' });
    expect(gaps(summary({}), none)).toMatchObject({ '이긴 비율': '–', 손익비: '–', '끝난 거래': '+13번' });
  });
});

const request: BacktestRequest = {
  strategy_id: 4, from: '2026-11-25', to: '2026-12-24', cash: 10_000_000, fee_pct: 0.015, tax_pct: 0.2,
};

describe('바뀐 설정', () => {
  it('달라진 것만 적는다', () => {
    const now = { ...request, from: '2026-12-18', cash: 5_000_000, symbols: ['005930', '000660'], leader: '042700' };
    expect(changedSettings(now, request, () => '삼성전자')).toEqual([
      { label: '기간', before: '11월 25일 (수) ~ 12월 24일 (목)', now: '12월 18일 (금) ~ 12월 24일 (목)' },
      { label: '시작 금액', before: '10,000,000원', now: '5,000,000원' },
      { label: '종목', before: '–', now: '삼성전자, 삼성전자' },
      { label: '기준 종목', before: '–', now: '삼성전자' },
    ]);
    expect(changedSettings(request, { ...request }, String)).toEqual([]);
  });
});

describe('견줄 실행', () => {
  const row = (id: number, strategy_id: number | null, over: Partial<BacktestRow> = {}) =>
    ({ id, strategy_id, name: '가', status: 'done', ...over }) as BacktestRow;
  const rows = [
    row(9, 4), row(8, 3), row(7, 4, { status: 'failed' }), row(6, 4),
    row(5, null), row(4, null, { name: '나' }), row(2, 4), row(1, null),
  ];
  it('같은 전략의 끝난 실행을 바로 앞의 것부터 준다', () => {
    expect(rivalsOf(rows, { id: 6, name: '가', strategy_id: 4 }).map((r) => r.id)).toEqual([2, 9]);
  });
  it('저장하지 않은 코드로 돌린 것은 이름으로 찾는다', () => {
    expect(rivalsOf(rows, { id: 5, name: '가', strategy_id: null }).map((r) => r.id)).toEqual([1]);
  });
});

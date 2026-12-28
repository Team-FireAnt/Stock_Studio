import type { Backtest, BacktestRequest, BacktestRow, BacktestSummary } from '../../api/types';
import { longDay, NONE, num, pct, share, signedWon, won } from '../../format';

/** 퍼센트끼리의 차이. 3% 와 2% 의 차이는 1%p 다 */
export const gapPct = (v: number, digits = 2) => pct(v, digits).replace('%', '%p');

interface Measure {
  label: string;
  value: (s: BacktestSummary) => number | null;
  show: (v: number | null) => string;
  gap: (v: number) => string;
  /** 오르내린 돈이라 빨강과 파랑으로 보일 수 있는 값 */
  signed?: boolean;
}

/** 나란히 놓을 숫자들 */
export const MEASURES: readonly Measure[] = [
  { label: '수익률', value: (s) => s.return_pct, show: pct, gap: gapPct, signed: true },
  { label: '손익', value: (s) => s.pnl, show: signedWon, gap: signedWon, signed: true },
  { label: '최대 낙폭', value: (s) => s.mdd_pct, show: pct, gap: gapPct },
  { label: '끝난 거래', value: (s) => s.trades, show: (v) => `${num(v)}번`, gap: (v) => `${count(v)}번` },
  { label: '이긴 비율', value: (s) => s.win_rate_pct, show: share, gap: (v) => gapPct(v, 1) },
  { label: '손익비', value: (s) => s.profit_factor, show: (v) => v?.toFixed(2) ?? NONE, gap: (v) => signed(v.toFixed(2)) },
  { label: '수수료와 세금', value: (s) => s.fees + s.taxes, show: won, gap: signedWon },
  { label: '막힌 매수', value: (s) => s.blocked, show: (v) => `${num(v)}번`, gap: (v) => `${count(v)}번` },
];

const signed = (text: string) => (Number(text) === 0 ? '0' : Number(text) > 0 ? `+${text}` : text.replace('-', '−'));
const count = (v: number) => signed(String(v));

/** 두 백테스트의 차이. 한쪽을 모르면 견줄 수 없다 */
export function gapOf({ value, gap }: Measure, now: BacktestSummary, before: BacktestSummary): string {
  const [a, b] = [value(now), value(before)];
  return a === null || b === null ? NONE : gap(a - b);
}

export interface Change {
  label: string;
  before: string;
  now: string;
}

/** 두 백테스트에서 다르게 준 설정 */
export function changedSettings(
  now: BacktestRequest, before: BacktestRequest, nameOf: (symbol: string) => string,
): Change[] {
  const stocks = (symbols: string[] = []) => symbols.map(nameOf).join(', ') || NONE;
  const period = (r: BacktestRequest) => (r.from === r.to ? longDay(r.from) : `${longDay(r.from)} ~ ${longDay(r.to)}`);
  const all: Change[] = [
    { label: '기간', before: period(before), now: period(now) },
    { label: '시작 금액', before: won(before.cash), now: won(now.cash) },
    { label: '수수료', before: `${before.fee_pct}%`, now: `${now.fee_pct}%` },
    { label: '세금', before: `${before.tax_pct}%`, now: `${now.tax_pct}%` },
    { label: '종목', before: stocks(before.symbols), now: stocks(now.symbols) },
    { label: '기준 종목', before: before.leader ? nameOf(before.leader) : NONE, now: now.leader ? nameOf(now.leader) : NONE },
  ];
  return all.filter((c) => c.before !== c.now);
}

/** 견줄 수 있는 다른 백테스트. 같은 전략의 끝난 것이고, 이것보다 앞선 것이 먼저 온다 */
export function rivalsOf(rows: readonly BacktestRow[], me: Pick<Backtest, 'id' | 'name' | 'strategy_id'>) {
  const sameStrategy = (r: BacktestRow) =>
    r.strategy_id === me.strategy_id && (r.strategy_id !== null || r.name === me.name); // 저장하지 않은 코드는 번호가 없다
  const same = rows.filter((r) => r.id !== me.id && r.status === 'done' && sameStrategy(r));
  const older = same.filter((r) => r.id < me.id).sort((a, b) => b.id - a.id);
  return [...older, ...same.filter((r) => r.id > me.id).sort((a, b) => a.id - b.id)];
}

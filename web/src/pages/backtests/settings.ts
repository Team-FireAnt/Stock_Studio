import type { BacktestRequest, Strategy } from '../../api/types';

/** 설정 칸에 적힌 것. 빈칸은 null */
export interface Settings {
  strategy: number | null;
  from: string;
  to: string;
  cash: number | null;
  /** 퍼센트. 0.015 는 0.015% */
  fee: number | null;
  /** 팔 때만 내는 세금. 퍼센트 */
  tax: number | null;
  /** 사고팔 종목. 코드에는 종목이 적혀 있지 않아서 여기서 고른다 */
  symbols: string[];
  /** 코드의 leader 가 가리키는 기준 종목. 쓰지 않는 전략이면 보내지 않는다 */
  leader: string | null;
}

/** 서버가 받는 범위 */
export const CASH = { min: 100_000, max: 10_000_000_000 };
export const FEE = { min: 0, max: 1 };
export const TAX = { min: 0, max: 1 };
/** 한 번에 돌릴 수 있는 종목의 수와, 종목 수 × 평일 수(#89) */
export const MOST_STOCKS = 10;
export const MOST_LOAD = 60;
/** 서버가 돌릴 수 있는 첫날(분봉이 저장되기 시작한 날)과, 한 번에 돌리는 가장 긴 기간(달력의 날 수) */
export const FIRST_DAY = '2026-12-11';
export const MOST_SPAN = 31;

const USUAL = { cash: 10_000_000, fee: 0.015, tax: 0.2, symbols: [] as string[], leader: null };

export const QUICK = [
  { value: '5', label: '최근 5일' },
  { value: '10', label: '최근 10일' },
  { value: 'all', label: '전체' },
] as const;
export type Quick = (typeof QUICK)[number]['value'];

/** 시세가 저장된 날(days, 오래된 것부터) 가운데 마지막 며칠 */
export function quickRange(days: readonly string[], quick: Quick): Pick<Settings, 'from' | 'to'> {
  const some = quick === 'all' ? days : days.slice(-Number(quick));
  return { from: some[0] ?? '', to: some.at(-1) ?? '' };
}

/** 저장된 날이 많아서 전체와 다른 기간이 되는 빠른 버튼. 고를 것이 하나뿐이면 비어 있다 */
export function quicksFor(days: readonly string[]): readonly (typeof QUICK)[number][] {
  const some = QUICK.filter(({ value }) => value === 'all' || days.length > Number(value));
  return some.length > 1 ? some : [];
}

/** 고른 기간과 똑같은 빠른 버튼. 저장된 날이 적어 여럿이 같으면 가장 긴 이름을 고른다 */
export const quickOf = (days: readonly string[], { from, to }: Pick<Settings, 'from' | 'to'>): Quick | undefined =>
  QUICK.findLast(({ value }) => {
    const range = quickRange(days, value);
    return range.from === from && range.to === to;
  })?.value;

/** 기간에 든 거래일의 수 */
export const daysIn = (days: readonly string[], { from, to }: Pick<Settings, 'from' | 'to'>) =>
  days.filter((day) => from <= day && day <= to).length;

/** 기간에 든 평일의 수. 서버가 한 번에 돌리는 양을 이것으로 센다 */
export function weekdaysIn({ from, to }: Pick<Settings, 'from' | 'to'>): number {
  if (!from || !to) return 0;
  let count = 0;
  for (let t = Date.parse(from); t <= Date.parse(to); t += 86_400_000) if (![0, 6].includes(new Date(t).getUTCDay())) count++;
  return count;
}

/** 처음 채워 둘 설정. asked 는 다른 화면에서 고르고 온 전략의 번호다 */
export function firstSettings(list: readonly Strategy[], days: readonly string[], asked: number | null): Settings {
  const usable = list.find((s) => !s.chart_only && s.ok) ?? list[0];
  const chosen = list.find((s) => s.id === asked) ?? usable;
  return { strategy: chosen?.id ?? null, ...quickRange(days, '5'), ...USUAL };
}

/** 지난 백테스트의 설정을 다시 칸에 채운다 */
export const settingsOf = (r: BacktestRequest): Settings => ({
  strategy: r.strategy_id ?? null, from: r.from, to: r.to, cash: r.cash, fee: r.fee_pct, tax: r.tax_pct,
  symbols: r.symbols ?? [], leader: r.leader ?? null,
});

/** 칸마다의 문제. 비어 있으면 돌릴 수 있다 */
export type Trouble = Partial<Record<keyof Settings, string>>;

/** needsLeader 는 전략의 코드가 기준 종목(leader)을 쓰는지다 */
export function troubleOf(s: Settings, strategy: Strategy | undefined, needsLeader = false): Trouble {
  const out: Trouble = {};
  if (!strategy) out.strategy = '돌릴 전략을 골라 주세요.';
  else if (!strategy.ok) out.strategy = `코드에 고칠 곳이 ${strategy.errors}곳 있어요.`;
  else if (strategy.chart_only) out.strategy = '사고파는 규칙이 없는 전략이에요. 매수 규칙을 더한 뒤에 돌려 주세요.';
  const load = s.symbols.length * weekdaysIn(s);
  if (s.symbols.length === 0) out.symbols = '사고팔 종목을 골라 주세요.';
  else if (s.symbols.length > MOST_STOCKS) out.symbols = `종목은 ${MOST_STOCKS}개까지 고를 수 있어요.`;
  if (needsLeader && !s.leader) out.leader = '기준 종목을 골라 주세요.';
  if (!s.from || !s.to) out.from = '저장된 시세가 없어요.';
  else if ((Date.parse(s.to) - Date.parse(s.from)) / 86_400_000 >= MOST_SPAN) out.from = `한 번에 ${MOST_SPAN}일까지 돌릴 수 있어요.`;
  else if (load > MOST_LOAD) out.from = `종목 수 × 평일 수는 ${MOST_LOAD}까지 돌릴 수 있어요. 지금은 ${load}이에요.`;
  if (s.cash === null || s.cash < CASH.min || s.cash > CASH.max) out.cash = '10만 원부터 100억 원까지 적을 수 있어요.';
  if (s.fee === null || s.fee < FEE.min || s.fee > FEE.max) out.fee = '0%부터 1%까지 적을 수 있어요.';
  if (s.tax === null || s.tax < TAX.min || s.tax > TAX.max) out.tax = '0%부터 1%까지 적을 수 있어요.';
  return out;
}

/** 문제가 없는 설정을 서버에 보낼 모양으로 바꾼다 */
export const requestOf = (s: Settings, needsLeader: boolean): BacktestRequest => ({
  strategy_id: s.strategy!, symbols: s.symbols, leader: needsLeader ? s.leader : null,
  from: s.from, to: s.to, cash: s.cash!, fee_pct: s.fee!, tax_pct: s.tax!,
});

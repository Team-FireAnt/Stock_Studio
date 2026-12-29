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
/** 한 번에 고를 수 있는 종목의 수(#89). 장중에 켜 두는 전략은 10개, 지난 날을 돌리는 백테스트는 20개까지다 */
export const MOST_STOCKS = 10;
export const MOST_RUN_STOCKS = 20;
/** 서버에 1분봉이 있는 첫날. 12월 11일 앞의 봉은 증권사에서 받아 둔 것이다 */
export const FIRST_DAY = '2026-01-02';
/**
 * 이날부터는 저장된 봉이 없어 서버가 체결로 봉을 만든다. 그래서 이날부터의 종목 수 × 평일 수는 60까지다(#89).
 * 그 앞의 날은 얼마든지 돌릴 수 있다
 */
export const FIRST_TICK_DAY = '2026-12-28';
export const MOST_LOAD = 60;

const USUAL = { cash: 10_000_000, fee: 0.015, tax: 0.2, symbols: [] as string[], leader: null };

export const QUICK = [
  { value: '5', label: '최근 5일' },
  { value: '10', label: '최근 10일' },
  { value: '20', label: '최근 20일' },
] as const;
export type Quick = (typeof QUICK)[number]['value'];

/** 시세가 저장된 날(days, 오래된 것부터) 가운데 마지막 며칠 */
export function quickRange(days: readonly string[], quick: Quick): Pick<Settings, 'from' | 'to'> {
  const some = days.slice(-Number(quick));
  return { from: some[0] ?? '', to: some.at(-1) ?? '' };
}

/** 저장된 날이 그만큼 있는 빠른 버튼 */
export const quicksFor = (days: readonly string[]): readonly (typeof QUICK)[number][] =>
  QUICK.filter(({ value }) => days.length >= Number(value));

/** 고른 기간과 똑같은 빠른 버튼 */
export const quickOf = (days: readonly string[], { from, to }: Pick<Settings, 'from' | 'to'>): Quick | undefined =>
  quicksFor(days).find(({ value }) => {
    const range = quickRange(days, value);
    return range.from === from && range.to === to;
  })?.value;

/** 기간에 든 거래일의 수 */
export const daysIn = (days: readonly string[], { from, to }: Pick<Settings, 'from' | 'to'>) =>
  days.filter((day) => from <= day && day <= to).length;

/** 기간에 든 평일 가운데 since 부터의 날 수. 서버가 한 번에 돌리는 양을 이것으로 센다 */
export function weekdaysIn({ from, to }: Pick<Settings, 'from' | 'to'>, since = FIRST_TICK_DAY): number {
  if (!from || !to) return 0;
  let count = 0;
  for (let t = Date.parse(from < since ? since : from); t <= Date.parse(to); t += 86_400_000) if (![0, 6].includes(new Date(t).getUTCDay())) count++;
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
  else if (s.symbols.length > MOST_RUN_STOCKS) out.symbols = `종목은 ${MOST_RUN_STOCKS}개까지 고를 수 있어요.`;
  if (needsLeader && !s.leader) out.leader = '기준 종목을 골라 주세요.';
  if (!s.from || !s.to) out.from = '저장된 시세가 없어요.';
  else if (load > MOST_LOAD) out.from = `12월 28일부터의 종목 수 × 평일 수는 ${MOST_LOAD}까지 돌릴 수 있어요. 지금은 ${load}이에요.`;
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

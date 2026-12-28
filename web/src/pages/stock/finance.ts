import type { Profile } from '../../api/types';
import { num } from '../../format';
import { readable } from '../../ui/number';

export type Span = 'year' | 'quarter';
type Row = Profile['financials'][number];

/** 보고서 하나가 담은 기간. 분기와 반기 보고서의 손익은 석 달 치라서 한 해 치인 사업보고서와 나란히 놓지 않는다 */
export interface When {
  span: Span;
  label: string;
  /** 오래된 것부터 늘어놓을 때 쓰는 수 */
  order: number;
}

const QUARTERS: Record<string, number> = { '1분기': 1, 반기: 2, '3분기': 3 };

/** "2025년 반기보고서" → 2025년 2분기. 모르는 이름이면 null */
export function whenOf(period: string): When | null {
  const [, year, kind] = /^(\d{4})년 (사업|반기|1분기|3분기)보고서$/.exec(period) ?? [];
  if (!year || !kind) return null;
  if (kind === '사업') return { span: 'year', label: `${year}년`, order: Number(year) * 10 };
  const quarter = QUARTERS[kind]!;
  return { span: 'quarter', label: `${year.slice(2)}년 ${quarter}분기`, order: Number(year) * 10 + quarter };
}

/** 차트로 볼 수 있는 항목. 회사마다 이름이 조금씩 다르다 */
export const ACCOUNTS = [
  { id: 'sales', label: '매출', match: /^(매출액|영업수익|수익\(매출액\))/ },
  { id: 'profit', label: '영업이익', match: /^영업이익/ },
  { id: 'net', label: '순이익', match: /^당기순이익/ },
] as const;
export type AccountId = (typeof ACCOUNTS)[number]['id'];

export interface Point {
  label: string;
  amount: number;
  /** 한 해 전 같은 기간의 값 */
  before: number | null;
}

/**
 * 한 항목이 기간마다 얼마였는지, 오래된 것부터.
 * 사업보고서에는 전년도 값도 함께 적혀 있어서, 가장 오래된 보고서의 한 해 앞까지 볼 수 있다.
 */
export function pointsOf(rows: readonly Row[], account: AccountId, span: Span): Point[] {
  const { match } = ACCOUNTS.find((a) => a.id === account)!;
  const found = new Map<number, Point>();
  for (const row of rows) {
    const when = whenOf(row.period);
    if (when?.span !== span || row.amount === null || !match.test(row.account) || found.has(when.order)) continue;
    found.set(when.order, { label: when.label, amount: row.amount, before: row.before });
  }
  const sorted = [...found].sort(([a], [b]) => a - b);
  const [oldest] = sorted;
  const points = sorted.map(([, point]) => point);
  if (span === 'year' && oldest && oldest[1].before !== null) {
    points.unshift({ label: `${oldest[0] / 10 - 1}년`, amount: oldest[1].before, before: null });
  }
  return points;
}

/** "15조 5,550억원". 억 아래는 반올림하고, 1억이 안 되면 만 원까지 적는다 */
export function wonText(v: number): string {
  const unit = Math.abs(v) >= 1e8 ? 1e8 : 1e4;
  return `${readable(Math.round(v / unit) * unit)}원`;
}

/** 표에 적는 억 단위의 숫자. 작은 회사의 값이 0 으로 보이지 않게 100억 아래는 소수 한 자리까지 적는다 */
export function inEok(v: number): string {
  const size = Math.abs(v) / 1e8;
  return (v < 0 ? '−' : '') + (size >= 100 ? num(size) : size.toFixed(1));
}

/** 한 해 전과 견준 한마디. 적자가 끼면 퍼센트가 뜻을 잃으므로 말로 적는다 */
export function comparedTo(before: number | null, amount: number): { pct: number } | { text: string } | null {
  if (before === null || before === 0) return null;
  if (before > 0 && amount >= 0) return { pct: (amount / before - 1) * 100 };
  if (before > 0) return { text: '적자로 바뀌었어요' };
  return { text: amount >= 0 ? '흑자로 바뀌었어요' : '적자가 이어졌어요' };
}

/** 배당 표에서 먼저 볼 항목. 나머지는 보고서에 적힌 순서 그대로 뒤에 온다 */
const FIRST = ['주당 현금배당금', '현금배당수익률', '현금배당성향', '현금배당금총액'];

export function dividendsFirst<T extends { item: string }>(rows: readonly T[]): T[] {
  const rank = ({ item }: T) => {
    const at = FIRST.findIndex((name) => item.includes(name));
    return at < 0 ? FIRST.length : at;
  };
  return [...rows].sort((a, b) => rank(a) - rank(b));
}

export interface Pivot<V> {
  /** 기간의 이름, 오래된 것부터 */
  columns: string[];
  rows: { name: string; group: string; cells: (V | null)[] }[];
}

interface Item<V> {
  period: string;
  name: string;
  group: string;
  value: V | null;
}

/** 보고서마다 흩어진 항목을, 항목이 줄이고 기간이 열인 표로 바꾼다. 최근 기간부터 most 개만 남긴다 */
export function pivot<V>(items: readonly Item<V>[], span: Span, most = 5): Pivot<V> {
  const whens = new Map<number, string>();
  for (const { period } of items) {
    const when = whenOf(period);
    if (when?.span === span) whens.set(when.order, when.label);
  }
  const orders = [...whens.keys()].sort((a, b) => a - b).slice(-most);
  const rows = new Map<string, Pivot<V>['rows'][number]>();
  for (const { period, name, group, value } of items) {
    const at = orders.indexOf(whenOf(period)?.order ?? -1);
    if (at < 0) continue;
    const key = `${group} ${name}`;
    const row = rows.get(key) ?? { name, group, cells: orders.map(() => null) };
    row.cells[at] ??= value; // 손익계산서와 포괄손익계산서에 같은 이름이 두 번 나오면 앞의 것을 쓴다
    rows.set(key, row);
  }
  return { columns: orders.map((o) => whens.get(o)!), rows: [...rows.values()] };
}

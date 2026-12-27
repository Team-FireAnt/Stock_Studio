import { query } from '../../api/client';
import type { Market, RankSort } from '../../api/types';
import { pct } from '../../format';
import { MARKET } from '../../ui/market';
import { readable } from '../../ui/number';

/** 거르는 조건. 서버의 /ranking 과 주소창이 같은 이름을 쓴다. 없는 것은 거르지 않는다 */
export interface Filters {
  market?: Market;
  theme?: string;
  /** 등락률(%) */
  min_change?: number;
  max_change?: number;
  /** 거래대금(원) */
  min_value?: number;
  /** 현재가(원) */
  min_price?: number;
  max_price?: number;
}
/** 주소에 남는 것. 주소를 보내면 받은 사람도 같은 표를 본다 */
export interface View {
  sort: RankSort;
  filters: Filters;
  /** 펼친 종목의 코드 */
  open: string | null;
}

/** 순위의 기준과, 단추에 뜨는 설명 */
export const SORTS: Record<RankSort, { label: string; about: string }> = {
  value: { label: '거래대금', about: '사고판 금액이 많은 순서예요' },
  volume: { label: '거래량', about: '사고판 주식 수가 많은 순서예요' },
  up: { label: '오름', about: '전일보다 많이 오른 순서예요' },
  down: { label: '내림', about: '전일보다 많이 내린 순서예요' },
  surge: { label: '5분 급등락', about: '최근 5분 동안 오르거나 내린 폭이 큰 순서예요' },
  volume_surge: { label: '거래량 급증', about: '거래량이 최근 5거래일의 같은 시각까지보다 많이 늘어난 순서예요' },
  watch: { label: '관심', about: '별을 누른 종목을 넣은 순서대로 보여 줘요' },
};
const isSort = (v: string | null): v is RankSort => v !== null && Object.hasOwn(SORTS, v);

// ---- 주소와 저장된 값 읽기: 손으로 고친 주소일 수 있어서, 뜻이 통하지 않는 값은 없는 것으로 본다 ----

const decimal = (text: string) => (text.trim() !== '' && Number.isFinite(Number(text)) ? Number(text) : undefined);
const amount = (text: string) => (/^\d{1,15}$/.test(text) ? Number(text) : undefined);

const READ: { [K in keyof Filters]-?: (text: string) => Filters[K] } = {
  market: (text) => (Object.hasOwn(MARKET, text) ? (text as Market) : undefined),
  theme: (text) => text || undefined,
  min_change: decimal,
  max_change: decimal,
  min_value: amount,
  min_price: amount,
  max_price: amount,
};
const KEYS = Object.keys(READ) as (keyof Filters)[];

/** 아는 조건만 정해진 순서로 남긴다. get 은 이름에 적힌 글자를 준다 */
function readFilters(get: (key: keyof Filters) => string | null): Filters {
  const pairs = KEYS.map((key) => [key, READ[key](get(key) ?? '')] as const);
  return Object.fromEntries(pairs.filter(([, value]) => value !== undefined));
}

export function readView(params: URLSearchParams): View {
  const sort = params.get('sort');
  return {
    sort: isSort(sort) ? sort : 'value',
    filters: readFilters((key) => params.get(key)),
    open: params.get('open'),
  };
}

/** 주소에 붙일 글. 처음 모습 그대로면 비어 있다 */
export const toSearch = ({ sort, filters, open }: View): string =>
  query({ sort: sort === 'value' ? undefined : sort, ...filters, open });

/** 저장해 둔 조건이 지금도 읽을 수 있는 모양인지 */
export function isFilters(v: unknown): v is Filters {
  if (typeof v !== 'object' || v === null) return false;
  const kept = readFilters((key) => (key in v ? String((v as Filters)[key]) : null));
  return Object.keys(v).length > 0 && JSON.stringify(kept) === JSON.stringify(ordered(v as Filters));
}

const place = ([key]: [string, unknown]) => KEYS.indexOf(key as keyof Filters);
const ordered = (filters: Filters) =>
  Object.fromEntries(Object.entries(filters).sort((a, b) => place(a) - place(b)));

export const sameFilters = (a: Filters, b: Filters) => JSON.stringify(ordered(a)) === JSON.stringify(ordered(b));

// ---- 글자 ------------------------------------------------------------------

/** "3" 은 "+3%", "2.5" 는 "+2.5%". 고른 숫자에 없는 0 을 덧붙이지 않는다 */
export function percent(v: number): string {
  const digits = String(v).split('.')[1]?.length ?? 0;
  return pct(v, Math.min(2, digits)).replace(/^−?0%$/, '0%');
}
export const money = (v: number) => `${readable(v)}원`;

/** 두 칸에 거꾸로 적었어도 작은 것이 앞에 오게 한다. 비운 칸은 없는 것이다 */
export function toRange(from: number | null, to: number | null): [min: number | undefined, max: number | undefined] {
  if (from !== null && to !== null && from > to) return [to, from];
  return [from ?? undefined, to ?? undefined];
}

/** "3% 이상", "5만원 이하", "1만원~5만원". 양쪽 다 비어 있으면 null */
export function rangeText(min: number | undefined, max: number | undefined, text: (v: number) => string): string | null {
  if (min !== undefined && max !== undefined) return `${text(min)}~${text(max)}`;
  if (min !== undefined) return `${text(min)} 이상`;
  return max === undefined ? null : `${text(max)} 이하`;
}

export type FilterKind = 'market' | 'theme' | 'change' | 'value' | 'price';
interface FilterDef {
  label: string;
  /** 값만 보고도 무슨 조건인지 알 수 있다. 숫자는 등락률인지 가격인지 이름이 있어야 안다 */
  plain?: boolean;
  /** 이것들을 지우면 조건이 풀린다 */
  keys: (keyof Filters)[];
  /** 걸려 있는 값. 걸려 있지 않으면 null */
  value: (f: Filters) => string | null;
}

/** 화면에서 고르는 조건 다섯 가지 */
export const FILTERS: Record<FilterKind, FilterDef> = {
  market: { label: '시장', plain: true, keys: ['market'], value: (f) => (f.market ? MARKET[f.market] : null) },
  theme: { label: '테마', plain: true, keys: ['theme'], value: (f) => f.theme ?? null },
  change: {
    label: '등락률', keys: ['min_change', 'max_change'],
    value: (f) => rangeText(f.min_change, f.max_change, percent),
  },
  value: { label: '거래대금', keys: ['min_value'], value: (f) => rangeText(f.min_value, undefined, money) },
  price: { label: '가격', keys: ['min_price', 'max_price'], value: (f) => rangeText(f.min_price, f.max_price, money) },
};

/** 걸린 조건 하나를 글로. "코스닥", "등락률 +3% 이상". 걸려 있지 않으면 null */
export function filterText(kind: FilterKind, filters: Filters): string | null {
  const { label, plain, value } = FILTERS[kind];
  const text = value(filters);
  return text === null || plain ? text : `${label} ${text}`;
}

/** 걸린 조건 모두를 한 줄로. "코스닥 · HBM · 등락률 +3% 이상" */
export const describeFilters = (filters: Filters): string =>
  (Object.keys(FILTERS) as FilterKind[])
    .map((kind) => filterText(kind, filters))
    .filter((text) => text !== null)
    .join(' · ');

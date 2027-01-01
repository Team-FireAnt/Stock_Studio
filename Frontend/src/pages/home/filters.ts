import { createSavedStore } from "@/lib/store";
import type { Market, RankingBy, RankingRow } from "@/lib/types";

// 순위 표의 조건. 주소에 남아서 새로 고치거나 주소를 보내도 같은 표가 나온다(FE-HOME-04).

export type SortKey = "change" | "value" | "volume";
/** 줄을 세우는 기준. 칸의 제목을 눌러 바꾼다(FE-HOME-03). */
export interface Sort { key: SortKey; desc: boolean }
export const DEFAULT_SORT: Sort = { key: "value", desc: true };
const SORT_KEYS: SortKey[] = ["change", "value", "volume"];
const FIELDS = { change: "change_pct", value: "value", volume: "volume" } as const;

/** 같은 칸을 다시 누르면 순서를 뒤집고, 다른 칸을 누르면 큰 것부터 세운다. */
export const nextSort = (now: Sort, key: SortKey): Sort => (now.key === key ? { key, desc: !now.desc } : { key, desc: true });

/** 서버가 그 순서로 세워 주는 기준. 없으면 모두 받아 화면에서 세운다. 오름과 내림은 오르거나 내린 종목만 온다. */
export function serverRanking({ key, desc }: Sort): RankingBy | null {
  if (key === "change") return desc ? "rise" : "fall";
  return desc ? key : null;
}

/** 값을 모르는 종목은 어느 순서에서나 맨 뒤다. */
export function sortRows(rows: RankingRow[], { key, desc }: Sort): RankingRow[] {
  const field = FIELDS[key];
  return [...rows].sort((a, b) => {
    const [left, right] = [a[field], b[field]];
    if (left == null || right == null) return left == null ? (right == null ? 0 : 1) : -1;
    return desc ? right - left : left - right;
  });
}

export interface Filters {
  sort: Sort;
  market: Market | null;
  theme: string | null;
  change: [number | null, number | null];
  value: [number | null, number | null]; // 원
  price: [number | null, number | null]; // 원
}

export const CHANGE_LIMIT = 30;
const EOK = 1e8;
/** 거래대금의 눈금(억 원). 양 끝은 그 바깥까지 모두라는 뜻이다. */
export const VALUE_STEPS = [100, 200, 300, 500, 700, 1000, 1500, 2000, 3000, 4000, 5000];
/** 막대의 두 손잡이는 0(가장 적은 것까지)부터 이 값(가장 많은 것까지)까지 움직인다. */
export const VALUE_END = VALUE_STEPS.length + 1;

const stepToWon = (place: number): number => VALUE_STEPS[Math.min(Math.max(place, 1), VALUE_STEPS.length) - 1] * EOK;
const wonToStep = (won: number): number => {
  const found = VALUE_STEPS.findIndex((step) => step * EOK >= won);
  return (found < 0 ? VALUE_STEPS.length - 1 : found) + 1;
};

export const valuePlaces = ([min, max]: Filters["value"]): [number, number] => [min === null ? 0 : wonToStep(min), max === null ? VALUE_END : wonToStep(max)];
/** 끝까지 민 손잡이는 가리지 않는다는 뜻이다. 다만 두 손잡이를 같은 끝에 모으면 그 끝의 눈금으로 가린다. */
export const valueRange = ([low, high]: [number, number]): Filters["value"] => [low === 0 ? null : stepToWon(low), high === VALUE_END ? null : stepToWon(high)];

const RANGES = ["change", "value", "price"] as const;

const numberOf = (text: string | null): number | null => {
  if (text === null || text.trim() === "") return null;
  const value = Number(text);
  return Number.isFinite(value) ? value : null;
};

export function readFilters(params: URLSearchParams): Filters {
  const key = params.get("sort");
  const market = params.get("market");
  const range = (name: string): [number | null, number | null] => [numberOf(params.get(`${name}_min`)), numberOf(params.get(`${name}_max`))];
  return {
    sort: { key: SORT_KEYS.find((item) => item === key) ?? DEFAULT_SORT.key, desc: params.get("dir") !== "asc" },
    market: market === "KOSPI" || market === "KOSDAQ" ? market : null,
    theme: params.get("theme") || null,
    change: range("change"), value: range("value"), price: range("price"),
  };
}

export function writeFilters(filters: Filters): URLSearchParams {
  const params = new URLSearchParams();
  if (filters.sort.key !== DEFAULT_SORT.key) params.set("sort", filters.sort.key);
  if (!filters.sort.desc) params.set("dir", "asc");
  if (filters.market) params.set("market", filters.market);
  if (filters.theme) params.set("theme", filters.theme);
  for (const name of RANGES) {
    const [min, max] = filters[name];
    if (min !== null) params.set(`${name}_min`, String(min));
    if (max !== null) params.set(`${name}_max`, String(max));
  }
  return params;
}

export const isFiltered = ({ market, theme, change, value, price }: Filters): boolean =>
  Boolean(market || theme) || [change, value, price].some(([min, max]) => min !== null || max !== null);

export const NO_FILTERS: Omit<Filters, "sort"> = { market: null, theme: null, change: [null, null], value: [null, null], price: [null, null] };

export const FILTER_NAME_LIMIT = 24;
export const savedFilters = createSavedStore<{ name: string; query: string }[]>("home:filters", []);
export const guideClosed = createSavedStore<boolean>("home:guide-closed", false);

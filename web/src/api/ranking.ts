import { ApiError, unlinked } from './client';
import { epochOf, marketGet } from './market';
import type { TeamStock } from './stocks';
import type { Market, Ranking, RankRow, RankSort } from './types';

/** 가장 최근 거래일에 거래된 종목의 순위(#97). 그날 거래가 없던 종목은 없다 */
export interface TeamRanking {
  /** 모든 종목 가운데 가장 늦은 체결 시각. 거래된 종목이 없으면 null */
  time: string | null;
  rows: (TeamStock & { rank: number })[];
}

/** 서버가 세어 주는 기준. 5분 급등락, 거래량 급증, 관심 종목은 받을 곳이 없다 */
const SORTS: Partial<Record<RankSort, string>> = { value: 'traded_value', volume: 'volume', up: 'up', down: 'down' };

/** 서버가 한 번에 주는 가장 많은 수 */
export const ALL = 3_000;

const day = (t: number) => new Date((t + 9 * 3_600) * 1_000).toISOString().slice(0, 10);
const numberOf = (text: string | null) => (text === null || text === '' ? undefined : Number(text));

/** 서버가 주지 않는 값은 지어내지 않고 비워 둔다. 하루의 선, 함께 있던 일, 테마가 그렇다 */
const rowOf = (s: TeamStock, rank: number): RankRow => ({
  symbol: s.code, name: s.name, market: s.market,
  price: s.price ?? s.prev_close, prev_close: s.prev_close,
  change: s.price !== null && s.prev_close !== null ? s.price - s.prev_close : null, change_pct: s.change_pct,
  open: null, high: null, low: null, volume: s.volume, value: s.traded_value, strength: null, market_cap: 0,
  t: s.time === null ? null : epochOf(s.time), limit: null, upper_limit: null, lower_limit: null,
  rank, spark: [], reason: null, surge_pct: null, volume_ratio: null, themes: [], watched: false,
});

/**
 * 화면이 쓰는 모양으로 바꾼다. 서버는 시장으로만 걸러 주므로 등락률, 거래대금, 가격 조건은 여기서 거른다.
 * 거른 뒤의 순서대로 번호를 다시 매긴다.
 */
export function rankingOf({ time, rows }: TeamRanking, sort: RankSort, asked: URLSearchParams): Ranking {
  const [minChange, maxChange, minValue, minPrice, maxPrice] =
    ['min_change', 'max_change', 'min_value', 'min_price', 'max_price'].map((key) => numberOf(asked.get(key)));
  const within = (v: number | null, min: number | undefined, max: number | undefined) =>
    (min === undefined && max === undefined) || (v !== null && (min === undefined || v >= min) && (max === undefined || v <= max));
  const kept = rows.filter((s) =>
    within(s.change_pct, minChange, maxChange) && within(s.traded_value, minValue, undefined) && within(s.price, minPrice, maxPrice));
  const at = time === null ? null : epochOf(time);
  const limit = numberOf(asked.get('limit')) ?? kept.length;
  return { day: at === null ? '' : day(at), at, sort, total: rows.length, rows: kept.slice(0, limit).map((s, i) => rowOf(s, i + 1)) };
}

/** 등락률, 거래대금, 가격으로 거르는지. 거르려면 모든 종목을 받아야 한다 */
export const narrows = (asked: URLSearchParams) =>
  ['min_change', 'max_change', 'min_value', 'min_price', 'max_price'].some((key) => asked.has(key));

/** 화면이 묻는 /ranking?sort=…&limit=… 을 시세 서버에 묻는다. 서버가 세지 않는 기준과 테마는 받을 곳이 없다 */
export async function fetchRanking(search: string, signal?: AbortSignal): Promise<Ranking> {
  const asked = new URLSearchParams(search);
  const sort = (asked.get('sort') ?? 'value') as RankSort;
  const teamSort = SORTS[sort];
  if (!teamSort || asked.has('theme')) throw unlinked();
  const count = narrows(asked) ? ALL : Math.min(numberOf(asked.get('limit')) ?? 50, ALL);
  const market = (asked.get('market') ?? undefined) as Market | undefined;
  const team = await marketGet<TeamRanking>('/ranking', { sort: teamSort, market, count }, signal).catch((e: unknown) => {
    throw e instanceof ApiError && e.status === 404 ? unlinked() : e;
  });
  return rankingOf(team, sort, asked);
}

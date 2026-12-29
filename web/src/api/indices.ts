import { ApiError, unlinked } from './client';
import { epochOf, marketGet } from './market';
import type { IndexCard, Indices, Market } from './types';

/** 코스피와 코스닥의 가장 최근 값(#97). 장이 끝난 뒤나 쉬는 날에는 마지막 거래일의 값이고, 값이 없는 지수는 빠진다 */
export interface TeamIndices {
  indices: {
    /** "KOSPI", "KOSDAQ" */
    name: string;
    /** 지수의 값 */
    value: number;
    /** 전일보다 오르내린 정도(%) */
    change_pct: number;
    time: string;
  }[];
}

const NAMES: Record<Market, string> = { KOSPI: '코스피', KOSDAQ: '코스닥' };
const isMarket = (name: string): name is Market => name in NAMES;

/**
 * 화면이 쓰는 모양으로 바꾼다. 서버는 값과 등락률만 준다.
 * 하루의 선, 거래대금, 오르고 내린 종목 수는 받는 곳이 없어 비워 둔다.
 */
export function indicesOf({ indices }: TeamIndices): Indices {
  const items: IndexCard[] = indices.flatMap(({ name, value, change_pct }) =>
    isMarket(name)
      ? [{ market: name, name: NAMES[name], level: value, change_pct, up: null, flat: null, down: null, value: null, line: [] }]
      : []);
  const times = indices.map((i) => epochOf(i.time)).filter(Number.isFinite);
  const at = times.length ? Math.max(...times) : null;
  const day = at === null ? '' : new Date((at + 9 * 3_600) * 1_000).toISOString().slice(0, 10);
  return { day, at, items, note: '' };
}

/** 서버에 지수를 주는 곳이 아직 없으면 받을 곳이 없는 것으로 본다 */
export const fetchIndices = (signal?: AbortSignal): Promise<Indices> =>
  marketGet<TeamIndices>('/indices', {}, signal).then(indicesOf, (e: unknown) => {
    throw e instanceof ApiError && e.status === 404 ? unlinked() : e;
  });

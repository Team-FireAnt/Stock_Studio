import { useState } from 'react';
import { query, useApi } from '../../api/client';
import { ALL, narrows } from '../../api/ranking';
import type { Ranking } from '../../api/types';
import type { View } from './view';

/** 순서를 새로 읽는 간격(초). 서버가 10초에 한 번만 새로 센다(#97) */
export const EVERY_S = 10;
/** 거르지 않을 때 보여 주는 종목 수. 모두 받으면 답이 500KB 를 넘어서, 등락률이나 가격으로 거를 때만 모두 받는다 */
const TOP = 100;

interface Shown {
  path: string;
  ranking: Ranking;
}

/** 고른 기준과 조건의 순위. 다른 순위를 읽는 동안에는 빈 표 대신 보던 표를 준다 */
export function useRanking({ sort, filters }: Pick<View, 'sort' | 'filters'>) {
  const asked = query({ sort, ...filters });
  const path = `/ranking${query({ sort, ...filters, limit: narrows(new URLSearchParams(asked)) ? ALL : TOP })}`;
  const { data, error, reload } = useApi<Ranking>(path, { every: EVERY_S * 1_000 });
  const [last, setLast] = useState<Shown | null>(null);
  const shown = data ? { path, ranking: data } : last;
  if (shown && (shown.path !== last?.path || shown.ranking !== last.ranking)) setLast(shown);
  return {
    ranking: shown?.ranking,
    /** 지금 보여 주는 순위의 주소. 순서를 지킬지 정할 때 다른 순위인지 견준다 */
    scope: shown?.path ?? path,
    /** 새로 고른 것을 아직 읽는 중 */
    waiting: shown?.path !== path,
    error: data ? null : error,
    reload,
  };
}

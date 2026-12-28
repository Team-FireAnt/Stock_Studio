import type { ReactNode } from 'react';
import type { Quote, RankRow, RankSort } from '../../api/types';
import { NONE, short } from '../../format';
import { Change } from '../../ui';

interface Metric {
  label: string;
  /** 낱말의 뜻 */
  help?: string;
  /** 가격과 거래량은 실시간 시세에서, 나머지는 5초마다 읽는 순위에서 온다 */
  text: (quote: Quote, row: RankRow) => ReactNode;
}

const VALUE: Metric = { label: '거래대금', text: (q) => short(q.value) };

/** 고른 순위의 기준이 되는 숫자. 등락률은 언제나 옆 열에 있으므로 나머지 순위에서는 거래대금을 보여 준다 */
const METRICS: Partial<Record<RankSort, Metric>> = {
  volume: { label: '거래량', text: (q) => short(q.volume) },
  surge: { label: '5분 변화', help: '최근 5분 동안 가격이 오르거나 내린 폭이에요', text: (_, r) => <Change pct={r.surge_pct} /> },
  volume_surge: {
    label: '평소 대비',
    help: '최근 5거래일의 같은 시각까지 평균 거래량과 견준 배수예요',
    text: (_, r) => (r.volume_ratio === null ? NONE : `${r.volume_ratio.toFixed(1)}배`),
  },
};
export const metricOf = (sort: RankSort): Metric => METRICS[sort] ?? VALUE;

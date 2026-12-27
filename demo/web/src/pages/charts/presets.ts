import { api } from '../../api/client';
import type { Graph, Quote, Ranking, StockRef } from '../../api/types';
import { josa } from '../stock/analysis/words';
import { partsOf } from '../stock/analysis/parts';
import { FIRST } from './board';

/** 칸을 한꺼번에 채울 종목들 */
export interface Preset {
  label: string;
  read: () => Promise<readonly StockRef[]>;
  /** 하나도 없을 때의 한 문장 */
  empty: string;
}

const ranked = (sort: string) => async () => (await api.get<Ranking>(`/ranking?sort=${sort}&limit=9`)).rows;

/** first 는 첫 칸의 종목. 이 종목과 납품으로 이어진 회사들을 함께 띄울 수 있다 */
export function presetsFor(first: StockRef | undefined): Preset[] {
  const partners = first && `${josa(first.name, '과', '와')} 납품으로 이어진 종목`;
  return [
    { label: '처음 배치의 종목', read: async () => FIRST.cells.flatMap((c) => c?.stock ?? []), empty: '' },
    {
      label: '관심 종목', empty: '시세가 있는 관심 종목이 없어요. 종목 이름 옆의 별을 눌러 넣을 수 있어요.',
      read: async () => (await api.get<Quote[]>('/watchlist')).filter((q) => q.change_pct !== null),
    },
    { label: '거래대금 상위', read: ranked('value'), empty: '아직 거래된 종목이 없어요.' },
    { label: '많이 오른 종목', read: ranked('up'), empty: '아직 거래된 종목이 없어요.' },
    ...(first && partners
      ? [{ label: partners, read: () => partnersOf(first), empty: `${partners} 가운데 시세가 있는 것이 없어요.` }]
      : []),
  ];
}

async function partnersOf(stock: StockRef): Promise<readonly StockRef[]> {
  const { suppliers, customers } = partsOf(await api.get<Graph>(`/graph/${stock.symbol}`));
  const priced = [...suppliers.nodes, ...customers.nodes].filter((n) => n.change_pct !== null);
  if (!priced.length) return [];
  // 그래프에는 시장이 없어서, 고른 종목만 이름표를 다시 읽는다
  const others = await Promise.all(priced.slice(0, 8).map((n) => api.get<StockRef>(`/stocks/${n.id}`)));
  return [stock, ...others];
}

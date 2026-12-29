import { api } from '../../../api/client';
import type { CompileOut, StockRef, Strategy } from '../../../api/types';
import { AMOUNTS, strategyName, strategySource } from './code';
import type { Rule } from './view';

type Named = Pick<StockRef, 'name'>;

/** 관계를 전략으로 옮겨 저장한다. 저장하기 전에 컴파일해 보고, 통과하는 코드가 없으면 검사가 말한 까닭을 던진다 */
export async function makeStrategy(leader: Named, target: Named, rule: Rule): Promise<Strategy> {
  const taken = (await api.get<Strategy[]>('/strategies')).map((s) => s.name);
  const name = strategyName(leader, target, taken);
  let why = '';
  for (const amount of AMOUNTS) {
    const source = strategySource(name, leader, target, rule, amount);
    const { ok, diagnostics } = await api.post<CompileOut>('/alchemy/compile', { source });
    const tooDear = diagnostics.some((d) => d.code === 'W_ORDER_LIMIT');
    if (ok && !tooDear) return api.post<Strategy>('/strategies', { source });
    why ||= diagnostics.find((d) => d.severity === 'error')?.message ?? '';
  }
  throw new Error(why || '주문 한도 때문에 이 종목을 살 수 없어요.');
}

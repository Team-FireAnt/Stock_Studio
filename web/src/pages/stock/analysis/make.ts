import { api } from '../../../api/client';
import { compileSource } from '../../../api/compile';
import type { StockRef, Strategy } from '../../../api/types';
import { strategyName, strategySource } from './code';
import type { Rule } from './view';

type Named = Pick<StockRef, 'name'>;

/** 관계를 전략으로 옮겨 저장한다. 저장하기 전에 검사해 보고, 통과하지 못하면 검사가 말한 까닭을 던진다 */
export async function makeStrategy(leader: Named, target: Named, rule: Rule): Promise<Strategy> {
  const taken = (await api.get<Strategy[]>('/strategies')).map((s) => s.name);
  const source = strategySource(leader, target, rule);
  const { ok, diagnostics } = await compileSource(source);
  if (!ok) throw new Error(diagnostics[0]?.message ?? '코드를 만들지 못했어요.');
  return api.post<Strategy>('/strategies', { name: strategyName(leader, target, taken), source });
}

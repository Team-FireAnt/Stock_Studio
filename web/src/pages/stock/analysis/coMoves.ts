import type { Graph, GraphContract, GraphKeyword, GraphMoves, GraphNode, GraphPair } from '../../../api/types';
import { josa } from './words';

/** 가운데 회사가 이만큼 이상 오른 날을 센다(%). 지식 그래프가 정한 값이고 답에는 적혀 있지 않다(#88) */
export const RISE_PCT = 3;

/** 그림과 주소에서 키워드를 가리키는 id. 종목 코드와 겹치지 않는다 */
export const wordId = (name: string) => `word:${name}`;

/** 가운데 회사와 다른 회사 사이의 함께 움직인 기록. 아직 재지 않은 짝이면 undefined 다 */
export const pairWith = ({ center, moves }: Pick<Graph, 'center' | 'moves'>, other: string): GraphPair | undefined =>
  moves?.pairs.find((p) => (p.from === other && p.to === center) || (p.from === center && p.to === other));

/** 두 회사 사이의 계약. 서버가 준 순서(나중에 알려진 것부터)다 */
export const contractsBetween = (contracts: readonly GraphContract[] | undefined, a: string, b: string): GraphContract[] =>
  (contracts ?? []).filter((c) => (c.from === a && c.to === b) || (c.from === b && c.to === a));

/** 두 회사 사이의 계약이 든 키워드의 이름. 서버가 준 순서(계약이 많은 것부터)다 */
export const keywordsBetween = (keywords: readonly GraphKeyword[] | undefined, a: string, b: string): string[] =>
  (keywords ?? [])
    .filter((k) => k.contracts.some((c) => (c.from === a && c.to === b) || (c.from === b && c.to === a)))
    .map((k) => k.name);

/** 날짜 띠의 왼쪽 끝과 오른쪽 끝. 회사를 바꿔 봐도 같은 날이 같은 자리에 오도록 모든 짝의 날로 정한다 */
export function spanOf(moves: GraphMoves): [string, string] | null {
  const all = moves.pairs.flatMap((p) => [...(p.hit_days ?? []), ...(p.miss_days ?? [])]).sort();
  return all.length ? [all[0]!, all.at(-1)!] : null;
}

/** 기록을 한 문장으로. 있었던 횟수만 말하고 까닭이나 앞일은 말하지 않는다 */
export function moveLine(center: GraphNode, other: GraphNode, pair: GraphPair, windowDays: number): string {
  if (pair.hit_days === null || pair.miss_days === null) return '주가 기록이 모자라서 세지 못했어요.';
  const hit = pair.hit_days.length;
  const all = hit + pair.miss_days.length;
  const rose = `최근 ${windowDays}거래일 중 ${center.name}의 주가가 ${RISE_PCT}% 이상 오른`;
  if (all === 0) return `${rose} 날이 없었어요.`;
  const also = `${josa(other.name, '이', '가')} 시장 평균보다 더`;
  return hit ? `${rose} ${all}일 가운데 ${hit}일, ${other.name}도 시장 평균보다 더 올랐어요.` : `${rose} ${all}일 가운데 ${also} 오른 날은 없어요.`;
}

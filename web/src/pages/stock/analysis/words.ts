import type { GraphEdge, GraphNode } from '../../../api/types';
import { hm } from '../../../format';
import type { Parts } from './parts';

// ---- 조사 ---------------------------------------------------------------------

/** 알파벳은 하나씩 읽는다. 받침이 있는 글자는 엘, 엠, 엔, 알이다. 회사 이름을 다르게 읽는 것만 따로 적는다 */
const ENDS_LIKE_LETTER = /[LMNR]$/;
const READ: Record<string, boolean> = { NAVER: false, 'S-Oil': true, 'LS ELECTRIC': true, SIMPAC: true, SOOP: true };

function hasFinal(name: string): boolean {
  const last = name.charCodeAt(name.length - 1) - '가'.charCodeAt(0);
  return READ[name] ?? (last >= 0 && last < 11_172 ? last % 28 > 0 : ENDS_LIKE_LETTER.test(name));
}
/** josa('한미반도체', '이', '가') → "한미반도체가" */
export const josa = (name: string, after: string, open: string) => name + (hasFinal(name) ? after : open);

// ---- 점과 선 -------------------------------------------------------------------

/** 점의 이름. 테마는 낱말만으로 무엇인지 알기 어렵다 */
export const titleOf = (n: GraphNode) => (n.kind === 'theme' ? `${n.name} 테마` : n.name);

/** 점의 둘째 줄: 가운데 종목과 어떻게 이어졌는지. 납품이면 물건, 테마면 그 테마에 든 까닭 */
export function noteOf({ center, nodes, edges }: Parts, n: GraphNode): string {
  if (n === center) return '';
  if (n.kind === 'market') return '상장된 시장';
  const joined = (list: GraphEdge[]) => [...new Set(list.map((e) => e.label))].join(', ');
  if (n.kind === 'event') {
    const own = edges.filter((e) => e.from === n.id);
    const about = nodes.find((m) => m.id === own[0]?.to && m !== center)?.name;
    return [about, joined(own), n.t !== null && hm(n.t)].filter(Boolean).join(' ');
  }
  if (n.kind === 'theme') return joined(edges.filter((e) => e.from === center.id && e.to === n.id));
  const touching = edges.filter((e) => e.from === n.id || e.to === n.id);
  return joined(touching.filter((e) => e.kind === 'supplies')) || joined(touching.filter((e) => e.kind === 'theme'));
}

/** 가운데 종목과 이어진 선이 모두 확인되지 않은 것인지 */
export function unchecked({ edges }: Parts, n: GraphNode): boolean {
  const own = edges.filter((e) => e.from === n.id || e.to === n.id);
  const main = own.filter((e) => e.kind === 'supplies');
  return (main.length ? main : own).every((e) => !e.verified);
}

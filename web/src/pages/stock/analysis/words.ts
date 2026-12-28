import type { EdgeHistory, GraphEdge, GraphNode } from '../../../api/types';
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

/** 그림의 상자에서 이름 아래에 적는 말. 자리가 좁아서 테마라는 말은 이름 대신 여기에 적는다 */
export const aboutOf = (parts: Parts, n: GraphNode) =>
  [n.kind === 'theme' && '테마', n.kind !== 'event' && unchecked(parts, n) && '확인 안 됨', noteOf(parts, n)]
    .filter(Boolean).join(' · ');

/** 가운데 종목과 이어진 선이 모두 확인되지 않은 것인지 */
export function unchecked({ edges }: Parts, n: GraphNode): boolean {
  const own = edges.filter((e) => e.from === n.id || e.to === n.id);
  const main = own.filter((e) => e.kind === 'supplies');
  return (main.length ? main : own).every((e) => !e.verified);
}

// ---- 과거 기록 -------------------------------------------------------------------

/** 기록을 한 문장으로. 있었던 횟수만 말하고 까닭이나 앞일은 말하지 않는다 */
export function recordLine({ from, to, rule, days, events, followed }: EdgeHistory): string {
  const jump = `${josa(from.name, '이', '가')} 장중에 한 번이라도 전날보다 ${rule.leader_pct}% 이상 오른`;
  if (events === 0) return `최근 ${days}거래일 동안 ${jump} 날 가운데 셀 수 있는 날이 없어요.`;
  const then = `${josa(to.name, '이', '가')} ${rule.within_min}분 안에 ${rule.follow_pct}% 이상 더`;
  const counted = `최근 ${days}거래일 동안 ${jump} 날 ${events}번 가운데`;
  return followed ? `${counted} ${followed}번, ${then} 올랐어요.` : `${counted} ${then} 오른 날은 없어요.`;
}

import type { Side, Step, Target } from './edit';
import { panelsOf, treeAt, type Rules, type Split } from './tree';

/** 패널이 어디에 놓이는지 적는 말. 끄는 동안의 이름표와 화면 낭독기가 같은 말을 쓴다. */

const SIDE: Record<Side, string> = { left: '왼쪽', right: '오른쪽', above: '위', below: '아래' };
const TOWARD: Record<Side, string> = { left: '왼쪽으로', right: '오른쪽으로', above: '위로', below: '아래로' };

/** "차트, 체결". 넷부터는 "차트 등 4개" 로 줄인다 */
export function namesOf(panels: readonly string[], rules: Rules): string {
  const labels = panels.map((name) => rules[name]!.label);
  return labels.length > 3 ? `${labels[0]} 등 ${labels.length}개` : labels.join(', ');
}

/** name 을 놓을 곳. "맨 왼쪽에", "차트, 체결 오른쪽에", "호가 자리에 탭으로" */
export function whereIs(name: string, { path, side }: Target, root: Split, rules: Rules): string {
  if (root.parts.length === 0) return '여기에';
  if (path.length === 0 && side !== 'tab') return `맨 ${SIDE[side]}에`;
  const there = namesOf(panelsOf(treeAt(root, path)).filter((panel) => panel !== name), rules);
  return side === 'tab' ? `${there} 자리에 탭으로` : `${there} ${SIDE[side]}에`;
}

/** 화살표 키로 옮긴 결과. 옮기지 못했으면 step 이 null 이다 */
export function toldOf(name: string, side: Side, step: Step | null, rules: Rules): string {
  if (!step) return `${TOWARD[side]}는 더 옮길 수 없어요.`;
  const past = namesOf(step.past, rules);
  const where = {
    out: `탭에서 꺼내 ${SIDE[side]}에`,
    past: `${past} ${SIDE[side]}에`,
    edge: `맨 ${SIDE[side]}에`,
    tab: `${past} 자리에 탭으로`,
  };
  return `${rules[name]!.label} 패널을 ${where[step.how]} 놓았어요.`;
}

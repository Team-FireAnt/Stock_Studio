import type { EdgeHistory } from '../../../api/types';

/** 앞 종목이 leader_pct % 오른 뒤 within_min 분 안에 뒤 종목이 follow_pct % 더 올랐는지 센다 */
export type Rule = EdgeHistory['rule'];

/** 주소에 남기는 것. 주소를 보내면 받은 사람도 같은 관계를 같은 규칙으로 본다 */
export interface View {
  /** 고른 점의 id. 없으면 첫 관계를 보여 준다 */
  see: string | null;
  rule: Rule;
  /** 앞 종목과 뒤 종목을 처음 정한 것과 반대로 볼지 */
  swap: boolean;
}

export const FIRST_RULE: Rule = { leader_pct: 3, follow_pct: 1, within_min: 30 };
/** 서버가 받는 범위 */
export const RULE_LIMIT = { pct: { min: 0.1, max: 30 }, minutes: { min: 1, max: 180 } };

const within = (v: number, { min, max }: { min: number; max: number }) => v >= min && v <= max;
export const validRule = ({ leader_pct, follow_pct, within_min }: Rule) =>
  within(leader_pct, RULE_LIMIT.pct) && within(follow_pct, RULE_LIMIT.pct)
  && within(within_min, RULE_LIMIT.minutes) && Number.isInteger(within_min);

export const sameRule = (a: { [K in keyof Rule]: number | null }, b: Rule) =>
  a.leader_pct === b.leader_pct && a.follow_pct === b.follow_pct && a.within_min === b.within_min;

/** "3-1-30". 손으로 고친 주소처럼 읽을 수 없으면 처음 규칙을 쓴다 */
const ruleText = (r: Rule) => `${r.leader_pct}-${r.follow_pct}-${r.within_min}`;
function readRule(text: string | null): Rule {
  const [leader_pct, follow_pct, within_min] = (text ?? '').split('-').map(Number);
  const rule = { leader_pct: leader_pct ?? NaN, follow_pct: follow_pct ?? NaN, within_min: within_min ?? NaN };
  return validRule(rule) ? rule : FIRST_RULE;
}

export const readView = (params: URLSearchParams): View => ({
  see: params.get('see'), rule: readRule(params.get('rule')), swap: params.has('swap'),
});

/** 처음 값과 같은 것은 적지 않아 주소를 짧게 둔다 */
export function writeView({ see, rule, swap }: View): URLSearchParams {
  const params = new URLSearchParams();
  if (see) params.set('see', see);
  if (!sameRule(rule, FIRST_RULE)) params.set('rule', ruleText(rule));
  if (swap) params.set('swap', '');
  return params;
}

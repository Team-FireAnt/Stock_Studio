import type { Store } from '../../state/store';
import { createKept } from './kept';
import { arrange, type Arrangement, type Rule, type Rules, type Size, type Split } from './tree';

/** 판의 너비마다 하나씩 있는 배치 */
export interface Plan {
  name: string;
  /** 판이 이만큼(px)은 넓어야 쓴다 */
  from: number;
  rules: Rules;
  first: Arrangement;
  /** 사용자가 고친 배치. 배치마다 따로 저장해야 너비가 다른 창끼리 서로의 것을 지우지 않는다 */
  saved: Store<unknown>;
  /** 휴대전화의 배치. 패널을 위에서부터 늘어놓고 화면을 내려 보므로 패널마다의 높이가 따로 있다. auto 는 내용만큼이다 */
  flow?: Readonly<Record<string, number | 'auto'>>;
}

/** 화면 하나의 판 */
export interface DeskDef<N extends string> {
  panels: Readonly<Record<N, Rule>>;
  /** 넓은 것부터 */
  plans: readonly Plan[];
}

export interface PlanSketch<N extends string> extends Pick<Plan, 'name' | 'from'> {
  /** 처음 배치. row, column, tabbed 로 적는다 */
  first: Split;
  /** 이 배치에서만 다른 처음 크기 */
  sizes?: Partial<Record<N, Size>>;
  flow?: Record<N, number | 'auto'>;
}

/** 휴대전화에서 편집하는 동안의 패널 크기. 낮춰 놓아야 한눈에 보고 옮긴다. 너비가 화면의 반을 넘어서 나란히 놓이지는 않는다 */
const COMPACT: Size = [300, 120];

export function defineDesk<N extends string>(name: string, panels: Record<N, Rule>, plans: readonly PlanSketch<N>[]): DeskDef<N> {
  const rulesFor = ({ sizes = {}, flow }: PlanSketch<N>): Rules => {
    const changed = (panel: N, { label, min, first, fills }: Rule): Rule =>
      flow ? { label, min: COMPACT, first: COMPACT } : { label, min, first: sizes[panel] ?? first, fills };
    return Object.fromEntries(Object.entries<Rule>(panels).map(([panel, rule]) => [panel, changed(panel as N, rule)]));
  };
  return {
    panels,
    plans: plans.map((plan) => {
      const rules = rulesFor(plan);
      return {
        name: plan.name, from: plan.from, flow: plan.flow, rules,
        first: arrange(plan.first, rules), saved: createKept(`stock-studio.desk.${name}.${plan.name}`),
      };
    }),
  };
}

/** 이 너비에 맞는 배치. 아무것도 맞지 않으면 가장 좁은 것이다 */
export const planFor = (plans: readonly Plan[], width: number): Plan => plans.find((p) => width >= p.from) ?? plans.at(-1)!;

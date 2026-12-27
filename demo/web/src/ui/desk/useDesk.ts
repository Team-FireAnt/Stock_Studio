import { useCallback, useMemo, useState } from 'react';
import { createStore, useStore } from '../../state/store';
import { has, show } from './edit';
import { planFor, type DeskDef, type Plan } from './plans';
import { groupsOf, isArrangement, type Arrangement } from './tree';

export interface DeskState<N extends string> {
  /** 지금 너비의 배치. 너비를 재기 전에는 없다 */
  plan: Plan | null;
  arrangement: Arrangement;
  /** 판에 나와 있는지. 탭 뒤에 숨어 있어도 나와 있는 것이다 */
  has: (name: N) => boolean;
  /** 탭 뒤에 숨은 패널을 앞으로 꺼낸다. 그래서 가려진 패널의 이름을 돌려준다 */
  show: (name: N) => string | null;
  /** 이 너비의 배치를 바꾼다. null 이면 처음 배치로 돌아간다 */
  save: (next: Arrangement | null) => void;
  /** 판이 제 너비를 알린다 */
  fit: (width: number) => void;
}

// 너비를 재기 전
const NOTHING: Arrangement = { root: { dir: 'column', parts: [] }, height: 0 };
const NONE_SAVED = createStore<unknown>(null);

/** 판의 상태. Desk 에 넘기고, 부르는 쪽에서는 어떤 패널이 나와 있는지 묻거나 꺼내 보인다 */
export function useDesk<N extends string>({ plans }: DeskDef<N>): DeskState<N> {
  const [plan, setPlan] = useState<Plan | null>(null);
  const kept = useStore(plan?.saved ?? NONE_SAVED);
  const arrangement = useMemo(
    () => (plan ? (isArrangement(kept, plan.rules) ? kept : plan.first) : NOTHING),
    [plan, kept],
  );
  const fit = useCallback((width: number) => setPlan(planFor(plans, width)), [plans]);

  const save = (next: Arrangement | null) => plan?.saved.set(next);
  function bring(name: N): string | null {
    const next = plan ? show(arrangement, plan.rules, name) : arrangement;
    if (next === arrangement) return null;
    save(next);
    return groupsOf(arrangement.root).find((group) => group.tabs.includes(name))!.shown;
  }
  return { plan, arrangement, has: (name) => has(arrangement, name), show: bring, save, fit };
}

import { useLayoutEffect } from 'react';
import type { StockDetail } from '../../../api/types';
import { toTick } from '../../../chart/scale';
import { createStore, useStore } from '../../../state/store';
import type { Aim, PriceKind } from '../order';

/** 주문 하나에 적는 값 */
export interface Values extends Aim {
  kind: PriceKind;
  /** 지정가. 호가창에서도 바꾼다 */
  price: number | null;
  quantity: number | null;
}

export type Mode = 'normal' | 'condition';
export type Action = 'buy' | 'sell' | 'change';

/** 주문 창에 적고 있는 것 */
export interface Draft extends Values {
  mode: Mode;
  action: Action;
  /** 정정하고 있는 주문과 고친 값. 정정 칸을 열지 않았으면 null */
  change: (Values & { id: number }) | null;
}

/** 일부만 바꾼다. 나머지는 그대로 둔다 */
export type Edit<T> = (change: Partial<T> | ((was: T) => Partial<T>)) => void;

const NEW: Draft = {
  mode: 'normal', action: 'buy', kind: 'limit', price: null, quantity: null, trigger: null, when: null, change: null,
};

/** 지금 가격에서 시작하는 지정가. 중간가로 체결된 가격은 호가 단위에 맞지 않아서 그대로는 주문할 수 없다 */
export const startAt = (now: number | null): number | null => (now === null ? null : toTick(now));

/** 종목마다 적고 있는 주문. 다른 탭이나 다른 화면에 다녀와도 남고, 새로고침하면 사라진다 */
const drafts = createStore<Record<string, Draft>>({});

export function useDraft({ symbol, price }: Pick<StockDetail, 'symbol' | 'price'>): [Draft, Edit<Draft>] {
  const draft = useStore(drafts)[symbol] ?? NEW;
  const edit: Edit<Draft> = (change) => drafts.set((all) => {
    const was = all[symbol] ?? NEW;
    return { ...all, [symbol]: { ...was, ...(typeof change === 'function' ? change(was) : change) } };
  });
  const { quantity, trigger } = draft;
  // 가격은 화면을 연 때의 것에서 시작한다. 수량도 조건도 적지 않고 떠났으면 돌아왔을 때도 그때의 가격에서 다시 시작한다
  useLayoutEffect(() => {
    if (quantity === null && trigger === null) edit({ price: startAt(price) });
  }, [symbol]);
  return [draft, edit];
}

/** 호가창에서 누른 가격을 넣는다. 정정 칸이 열려 있으면 그 주문에, 아니면 새 주문에 넣는다 */
export function pickPrice({ action, change }: Draft, price: number): Partial<Draft> {
  if (action !== 'change') return { price, kind: 'limit' };
  if (change) return { change: { ...change, price, kind: 'limit' } };
  return { price, kind: 'limit', action: 'buy' }; // 기다리는 주문만 보고 있으면 누른 가격이 보이는 곳으로 간다
}

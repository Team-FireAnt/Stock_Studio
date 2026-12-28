import { createSavedStore, createStore, useStore } from './store';

const TABS = ['watch', 'hold', 'recent'] as const;
/** 관심, 보유, 최근 본 */
export type DockTab = (typeof TABS)[number];
type Open = DockTab | null;

const saved = createSavedStore<Open>('dock', 'watch', (v): v is Open => v === null || TABS.includes(v as DockTab));

// 좁은 화면에서는 패널이 본문 위에 겹치므로 닫힌 채로 시작하고, 열고 닫은 것도 남기지 않는다. 폭은 Dock.module.css 와 같다.
const narrow = matchMedia('(max-width: 1199px)');
const open = createStore<Open>(narrow.matches ? null : saved.get());
narrow.addEventListener('change', () => open.set(narrow.matches ? null : saved.get()));

/** 오른쪽 패널에 열려 있는 것. 닫혀 있으면 null */
export const useDock = (): Open => useStore(open);

export function openDock(tab: Open) {
  open.set(tab);
  if (!narrow.matches) saved.set(tab);
}

/** 좁은 화면에서 본문을 가리고 있는 패널을 치운다. 넓은 화면에서는 아무 일도 하지 않는다 */
export function uncover() {
  if (narrow.matches) open.set(null);
}

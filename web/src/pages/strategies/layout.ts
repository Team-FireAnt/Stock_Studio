import { useLayoutEffect, useState, useSyncExternalStore, type RefObject } from 'react';
import { createSavedStore } from '../../state/store';

export type View = 'cards' | 'code' | 'both';

/** 전략 화면의 칸들. 켜고 끈 것과 크기를 이 브라우저에 기억한다 */
export interface Layout {
  list: boolean;
  charts: boolean;
  chat: boolean;
  /** 옆 칸의 너비(px) */
  listW: number;
  chatW: number;
  /** 가운데에서 차트 칸이 차지하는 높이(%) */
  chartsH: number;
  view: View;
}

export const INITIAL: Layout = {
  list: true, charts: true, chat: true, listW: 224, chatW: 336, chartsH: 52, view: 'cards',
};
export const LIMITS = { listW: [184, 320], chatW: [280, 480], chartsH: [30, 74] } as const;

const isLayout = (v: unknown): v is Layout => {
  const l = v as Partial<Layout> | null;
  const fits = (k: keyof typeof LIMITS) => Number(l?.[k]) >= LIMITS[k][0] && Number(l?.[k]) <= LIMITS[k][1];
  return (['list', 'charts', 'chat'] as const).every((k) => typeof l?.[k] === 'boolean')
    && (['listW', 'chatW', 'chartsH'] as const).every(fits)
    && ['cards', 'code', 'both'].includes(l?.view ?? '');
};

export const layout = createSavedStore<Layout>('stock-studio.strategies.layout', INITIAL, isLayout);
export const setLayout = (next: Partial<Layout>) => layout.set((prev) => ({ ...prev, ...next }));

/** 상자의 너비와 높이(px). 아직 재지 못했으면 0 */
export function useSize(ref: RefObject<HTMLElement | null>): { width: number; height: number } {
  const [size, setSize] = useState({ width: 0, height: 0 });
  useLayoutEffect(() => {
    const box = ref.current;
    if (!box) return;
    const measure = () =>
      setSize((old) => {
        const { clientWidth: width, clientHeight: height } = box;
        return old.width === width && old.height === height ? old : { width, height };
      });
    measure(); // 처음 그리기 전에 알아야 화면이 두 번 바뀌지 않는다
    const sized = new ResizeObserver(measure);
    sized.observe(box);
    return () => sized.disconnect();
  }, [ref]);
  return size;
}

/** 칸 하나의 값만 읽는다. 크기를 끄는 동안 다른 칸은 다시 그리지 않는다 */
export const useLayout = <K extends keyof Layout>(key: K): Layout[K] =>
  useSyncExternalStore(layout.subscribe, () => layout.get()[key]);

/** wide 칸 셋을 나란히, mid 목록은 버튼 뒤로, narrow 한 번에 한 칸 */
export type Mode = 'wide' | 'mid' | 'narrow';
export const modeOf = (width: number): Mode => (width >= 1160 ? 'wide' : width >= 884 ? 'mid' : 'narrow');

/** 차트 둘을 나란히 놓는 데 필요한 너비(px) */
const TWO = 660;
/**
 * 차트가 놓이는 가운데 칸에 차트 둘이 들어가는지. 가운데 칸을 직접 재면 옆 칸이 접히는 사이에 잠깐 좁아 보여서
 * 차트가 사라졌다 다시 뜬다. 그래서 전체 너비에서 옆 칸들을 뺀다.
 */
export function useRoomForTwo(width: number, mode: Mode): boolean {
  return useSyncExternalStore(layout.subscribe, () => {
    const { list, chat, listW, chatW } = layout.get();
    const sides = (mode === 'wide' && list ? listW + GAP : 0) + (mode !== 'narrow' && chat ? chatW + GAP : 0);
    return width - sides >= TWO;
  });
}
const GAP = 8;

/** 좁은 화면에서 지금 보는 칸 */
export type Tab = 'list' | 'strategy' | 'chat';

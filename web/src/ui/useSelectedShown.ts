import { useEffect, useRef } from 'react';
import { showInRow } from './scroll';

const SELECTED = '[aria-selected="true"], [aria-current="page"], label:has(:checked)';

/** 탭이나 버튼이 다 들어가지 않는 좁은 자리에서, 고른 것이 보이게 목록을 옮긴다. selected 가 바뀔 때마다 본다 */
export function useSelectedShown<E extends HTMLElement>(selected: string) {
  const ref = useRef<E>(null);
  useEffect(() => {
    const item = ref.current?.querySelector(SELECTED);
    if (item) showInRow(ref.current!, item);
  }, [selected]);
  return ref;
}

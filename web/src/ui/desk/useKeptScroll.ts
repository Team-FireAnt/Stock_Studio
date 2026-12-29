import { useEffect, useLayoutEffect, useRef, type RefObject } from 'react';

/**
 * 패널의 순서가 바뀌면 화면의 요소도 그 순서로 옮겨지는데, 브라우저는 옮긴 요소 안의 스크롤을 처음으로 되돌린다.
 * 스크롤할 때마다 자리를 적어 두었다가 순서가 바뀐 바로 뒤에 되살린다.
 */
export function useKeptScroll(box: RefObject<HTMLElement | null>, order: string) {
  const kept = useRef(new Map<Element, { left: number; top: number }>());

  useEffect(() => {
    const desk = box.current!;
    const note = ({ target }: Event) => {
      const { scrollLeft: left, scrollTop: top } = target as Element;
      kept.current.set(target as Element, { left, top });
    };
    desk.addEventListener('scroll', note, { capture: true, passive: true });
    return () => desk.removeEventListener('scroll', note, { capture: true });
  }, [box]);

  useLayoutEffect(() => {
    for (const [element, at] of kept.current) {
      if (element.isConnected) element.scrollTo({ ...at, behavior: 'instant' });
      else kept.current.delete(element);
    }
  }, [order]);
}

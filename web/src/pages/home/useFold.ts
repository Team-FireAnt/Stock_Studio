import { useCallback, useEffect, useLayoutEffect, useRef, type RefObject } from 'react';
import { calm, revealBy } from './motion';

const CLOSE_MS = 140;

/** 펼친 내용을 담은 상자. 줄 바로 아래의 줄에 있다 */
const foldOf = (line: Element) => line.nextElementSibling!.querySelector<HTMLElement>('div')!;

/** 위아래에 붙어 있는 띠와 표의 머리에 가려지지 않는 자리. 브라우저가 초점을 따라 스크롤할 때 남기는 만큼과 같다 */
function viewFor(line: Element) {
  const page = getComputedStyle(document.documentElement);
  const row = getComputedStyle(line);
  return {
    top: parseFloat(page.scrollPaddingTop) + parseFloat(row.scrollMarginTop),
    bottom: innerHeight - parseFloat(page.scrollPaddingBottom) - parseFloat(row.scrollMarginBottom),
  };
}

/**
 * 표의 줄을 펼치고 접는 함수. 위에 있던 다른 줄이 접혀도 누른 줄은 누른 자리에 그대로 있고, 펼친 내용이 화면 아래로
 * 넘치면 보이는 데까지 내린다. onOpen 은 언제나 같은 함수여야 줄마다 다시 그리지 않는다.
 */
export function useFold(
  table: RefObject<HTMLTableElement | null>,
  open: string | null,
  onOpen: (next: { open: string | null }) => void,
): (symbol: string, next: boolean) => void {
  const pressed = useRef<{ symbol: string; top: number } | null>(null);
  const lineOf = useCallback(
    (symbol: string) => table.current?.querySelector(`tr[data-symbol="${CSS.escape(symbol)}"]`) ?? null,
    [table],
  );

  const toggle = useCallback(async (symbol: string, next: boolean) => {
    const line = lineOf(symbol);
    if (!line) return;
    if (!next && !calm()) {
      const fold = foldOf(line);
      const closing = { gridTemplateRows: ['1fr', '0fr'] };
      await fold.animate(closing, { duration: CLOSE_MS, easing: 'ease-out', fill: 'forwards' }).finished;
      if (!fold.isConnected) return; // 접히는 사이에 다른 줄을 펼쳤다
    }
    pressed.current = { symbol, top: line.getBoundingClientRect().top };
    onOpen({ open: next ? symbol : null });
  }, [lineOf, onOpen]);

  useLayoutEffect(() => {
    const line = pressed.current && lineOf(pressed.current.symbol);
    if (line) scrollBy(0, line.getBoundingClientRect().top - pressed.current!.top);
  }, [open, lineOf]);

  useEffect(() => {
    const byHand = pressed.current !== null;
    pressed.current = null;
    // 주소를 받아 처음 연 화면이면 펼친 종목까지 내려간다. 뒤로 와서 보던 자리로 돌아온 화면은 건드리지 않는다
    const line = open !== null && (byHand || scrollY === 0) ? lineOf(open) : null;
    if (!line) return;
    const fold = foldOf(line);
    let left = false;
    // 다 펼쳐진 뒤에 내린다. 줄이 몇 개뿐이면 그 전에는 화면이 짧아서 내려갈 곳이 없다
    void Promise.allSettled(fold.getAnimations().map((a) => a.finished)).then(() => {
      if (left) return;
      const by = revealBy({ top: line.getBoundingClientRect().top, bottom: fold.getBoundingClientRect().bottom }, viewFor(line));
      if (by) scrollBy({ top: by, behavior: calm() ? 'auto' : 'smooth' });
    });
    return () => {
      left = true;
    };
  }, [open, lineOf]);
  return toggle;
}

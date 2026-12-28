import { Component, createRef, type ReactNode } from 'react';

/**
 * 다른 사람의 글이 끼어들어도 읽거나 쓰던 것이 화면에서 움직이지 않게 한다. 감싼 것 안에서는 li 를 글 하나로 본다.
 * 바뀌기 직전의 자리를 재야 해서 훅이 아니라 클래스다.
 */
export class Steady extends Component<{ children: ReactNode }> {
  private readonly box = createRef<HTMLDivElement>();

  override getSnapshotBeforeUpdate() {
    return hold(outermost(this.box.current!));
  }

  override componentDidUpdate(_props: unknown, _state: unknown, putBack: () => void) {
    putBack();
  }

  override render() {
    return <div ref={this.box} data-steady style={{ overflowAnchor: 'none' }}>{this.props.children}</div>;
  }
}

/** 댓글이 바뀌어도 그 글만이 아니라 목록 전체에서 읽던 것을 찾는다 */
function outermost(box: HTMLElement): HTMLElement {
  const outer = box.parentElement?.closest<HTMLElement>('[data-steady]');
  return outer ? outermost(outer) : box;
}

const topOf = (e: Element) => e.getBoundingClientRect().top;

/** 지금 자리를 재 둔다. 돌려준 함수를 바뀐 뒤에 부르면 그만큼 스크롤해서 제자리로 돌려놓는다 */
function hold(list: HTMLElement): () => void {
  const scroller = scrollerOf(list);
  const kept = keptIn(list, scroller);
  if (!kept) return () => void (list.style.paddingBottom = '');
  const before = topOf(kept);
  return () => {
    if (!kept.isConnected) return;
    scroller.scrollTop += topOf(kept) - before;
    const left = topOf(kept) - before;
    if (left < 1) return;
    // 목록이 짧아서 더 내려갈 곳이 없다. 목록 아래를 비워 그만큼 더 내려갈 자리를 만든다
    const end = scroller === document.scrollingElement ? innerHeight : scroller.getBoundingClientRect().bottom;
    const empty = Math.max(0, end - list.getBoundingClientRect().bottom);
    list.style.paddingBottom = `${(parseFloat(list.style.paddingBottom) || 0) + empty + left}px`;
    scroller.scrollTop += left;
  };
}

function scrollerOf(e: HTMLElement): Element {
  for (let up = e.parentElement; up; up = up.parentElement) {
    if (up !== document.body && /auto|scroll/.test(getComputedStyle(up).overflowY)) return up;
  }
  return document.scrollingElement!;
}

/** 움직이면 안 되는 것. 쓰거나 자판으로 누르려던 것, 마우스가 놓인 글, 스크롤해서 읽던 글의 차례로 찾는다 */
function keptIn(list: HTMLElement, scroller: Element): Element | undefined {
  const page = scroller === document.scrollingElement;
  const box = scroller.getBoundingClientRect();
  // scroll-padding 은 위아래에 붙은 띠에 가려지는 만큼이다
  const { scrollPaddingTop } = getComputedStyle(scroller);
  const top = (page ? 0 : box.top) + (parseFloat(scrollPaddingTop) || 0);
  const bottom = page ? innerHeight : box.bottom;
  const isSeen = (e: Element) => e.getBoundingClientRect().bottom > top && topOf(e) < bottom;

  const active = document.activeElement;
  // 마우스로 누른 단추에도 초점이 남지만 :focus-visible 은 아니다. 누르고 나서 쉬는 것이므로 붙들지 않는다
  if (active?.matches(':focus-visible') && !active.closest('dialog') && isSeen(active)) {
    if (list.contains(active) || active.matches('textarea, input[type="text"]')) return active;
  }

  // 맨 위에서는 새 글이 위에 나타나야 한다. 마우스를 올려 둔 글을 붙들면 새 글이 올 때마다 화면이 저절로 내려간다
  if (topOf(list) >= top) return undefined;
  const rows = [...list.querySelectorAll('li')];
  const pointed = rows.findLast((row) => row.matches(':hover'));
  if (pointed) return pointed;
  return rows.find((row) => topOf(row) >= top && isSeen(row)) ?? rows.find(isSeen);
}

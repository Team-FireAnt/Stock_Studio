export interface Size {
  width: number;
  height: number;
}
export interface Box extends Size {
  left: number;
  top: number;
}
/** 띄운 것을 기준의 왼쪽 끝, 가운데, 오른쪽 끝 가운데 어디에 맞출지 */
export type Align = 'start' | 'center' | 'end';
export interface Place {
  left: number;
  top: number;
  maxHeight: number;
}

const GAP = 6; // 기준과의 사이
const EDGE = 8; // 화면 가장자리와의 사이

/**
 * 띄울 것을 기준 바로 아래에 놓는다. 아래가 좁고 위가 더 넓으면 위에 놓는다.
 * 옆으로는 화면 밖에 나가지 않게 밀고, 그래도 길면 maxHeight 안에서 스크롤하게 한다.
 */
export function place(anchor: Box, size: Size, view: Size, align: Align): Place {
  const bottom = anchor.top + anchor.height;
  const below = view.height - EDGE - bottom - GAP;
  const above = anchor.top - EDGE - GAP;
  const up = size.height > below && above > below;
  const maxHeight = up ? above : below;

  const slack = anchor.width - size.width;
  const wanted = anchor.left + (align === 'start' ? 0 : align === 'end' ? slack : slack / 2);
  return {
    left: Math.max(EDGE, Math.min(wanted, view.width - EDGE - size.width)),
    top: up ? anchor.top - GAP - Math.min(size.height, maxHeight) : bottom + GAP,
    maxHeight,
  };
}

/** 화면에 떠 있는 panel 을 anchor 옆으로 옮긴다. panel 의 클래스가 정한 max-height 와 스크롤한 자리는 그대로 둔다 */
export function putBeside(anchor: Element, panel: HTMLElement, align: Align) {
  const scrolled = panel.scrollTop;
  panel.style.maxHeight = ''; // 본래 높이를 다시 잰다. 이때 내용이 다 들어가면 스크롤한 자리가 0 이 된다
  const size = panel.getBoundingClientRect();
  const view = { width: document.documentElement.clientWidth, height: window.innerHeight };
  const at = place(anchor.getBoundingClientRect(), size, view, align);
  panel.style.left = `${at.left}px`;
  panel.style.top = `${at.top}px`;
  if (size.height > at.maxHeight) panel.style.maxHeight = `${at.maxHeight}px`;
  panel.scrollTop = scrolled;
}

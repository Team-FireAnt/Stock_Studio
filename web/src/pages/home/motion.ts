/** 움직임을 줄여 달라고 해 둔 컴퓨터인지. CSS 의 움직임은 base.css 가 끄므로, 스크립트로 움직일 때만 본다 */
export const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

interface Span {
  top: number;
  bottom: number;
}

/** 상자(box)가 다 보이려면 화면을 얼마나 내려야 하는지(px). 다 들어오지 않으면 위쪽을 먼저 보여 준다 */
export function revealBy(box: Span, view: Span): number {
  if (box.top < view.top) return box.top - view.top;
  if (box.bottom > view.bottom) return Math.min(box.bottom - view.bottom, box.top - view.top);
  return 0;
}

import type { PointerEvent as Press } from 'react';
import { clamp } from '../number';

/** 누른 채 끄는 동안 포인터를 따라간다. 무엇을 끄는지는 모른다. */

export interface Held {
  /** 창에서의 자리(px) */
  x: number;
  y: number;
  /** 손가락이나 펜. 끌고 있는 것이 손에 가린다 */
  touch: boolean;
}
export interface Handlers {
  /** 집었을 때와, 그 뒤로 포인터나 화면이 움직일 때마다 */
  move: (at: Held) => void;
  drop: () => void;
  cancel: () => void;
}

/** 이만큼(px) 움직여야 끄는 것이다. 그냥 누른 것과 가른다 */
const FAR = 5;
/** 손가락은 이만큼(ms) 누르고 있어야 집는다. 그 전에 쓸면 화면을 내려 보려는 것이다 */
const HOLD = 300;

/**
 * 누른 때부터 뗄 때까지 따라간다. 포인터가 창의 위아래 끝에 가까우면 within 이 더 있는 쪽으로 화면을 움직인다.
 * 돌려준 함수를 부르면 아무것도 알리지 않고 그만둔다.
 * data-handle 이 붙은 손잡이는 손가락으로도 바로 끌린다. 그런 곳에는 CSS 에서 touch-action 을 none 으로 둔다.
 */
export function track(down: Press<HTMLElement>, within: Element, { move, drop, cancel }: Handlers): () => void {
  const { pointerId, clientX, clientY, currentTarget, target } = down;
  const touch = down.pointerType !== 'mouse';
  const waits = touch && !(target as Element).closest('[data-handle]');
  const timer = waits ? setTimeout(lift, HOLD) : undefined;
  const off = new AbortController();
  let at: Held = { x: clientX, y: clientY, touch };
  let state: 'pressed' | 'lifted' | 'over' = 'pressed';
  let stopScroll = () => {};

  function lift() {
    state = 'lifted';
    stopScroll = scrollNear(() => at.y, within);
    move(at);
  }
  function stop() {
    clearTimeout(timer);
    stopScroll();
    off.abort();
  }
  function giveUp() {
    stopScroll();
    if (state === 'lifted') cancel();
    state = 'over';
  }

  const on = <K extends keyof WindowEventMap>(type: K, f: (e: WindowEventMap[K]) => void) =>
    window.addEventListener(type, f, { signal: off.signal, capture: true });
  const mine = (f: (e: PointerEvent) => void) => (e: PointerEvent) => e.pointerId === pointerId && f(e);
  const lost = mine(() => {
    giveUp();
    stop();
  });
  on('pointermove', mine((e) => {
    if (!touch && e.buttons === 0) return lost(e); // 메뉴 위처럼 다른 곳에서 뗀 것은 알려 오지 않는다
    at = { x: e.clientX, y: e.clientY, touch };
    if (state === 'lifted') move(at);
    else if (state === 'pressed' && Math.hypot(at.x - clientX, at.y - clientY) >= FAR) waits ? stop() : lift();
  }));
  on('pointerup', mine(() => {
    stop();
    if (state === 'pressed') return;
    skipClick();
    if (state === 'lifted') drop();
  }));
  on('scroll', () => state === 'lifted' && move(at)); // 포인터는 그대로여도 그 밑의 것이 달라진다
  on('pointercancel', lost);
  on('lostpointercapture', lost);
  on('contextmenu', (e) => e.preventDefault()); // 길게 누르면 메뉴를 여는 기기가 있다
  on('selectstart', (e) => e.preventDefault()); // 사파리는 글자를 고를 수 없는 곳에서 끌기 시작해도 지나간 곳의 글자를 고른다
  on('keydown', (e) => {
    if (state !== 'lifted') return;
    e.stopPropagation(); // 끄는 동안 다른 키로 배치가 바뀌면 안 된다
    if (e.key === 'Escape') giveUp();
  });
  currentTarget.setPointerCapture(pointerId);
  return stop;
}

/** 끌다가 떼면 브라우저가 클릭으로도 알린다. 그 한 번은 버린다 */
function skipClick() {
  const off = new AbortController();
  const drop = (e: Event) => {
    e.preventDefault();
    e.stopPropagation();
  };
  window.addEventListener('click', drop, { capture: true, signal: off.signal });
  setTimeout(() => off.abort());
}

// ---- 창의 위아래 끝에서 화면 스크롤하기 ----

/** 끝에서 이만큼(px) 안에 들어오면 움직이고, 끝에 가까울수록 빠르다(px/초) */
const ZONE = 72;
const SPEED = 900;

/** 포인터가 창의 위나 아래 끝에 가까우면 화면을 움직인다. 돌려준 함수를 부르면 멈춘다 */
function scrollNear(y: () => number, within: Element): () => void {
  // 위아래 띠에 가리지 않는 곳. Shell.module.css 가 정한다
  const { scrollPaddingTop, scrollPaddingBottom } = getComputedStyle(document.documentElement);
  const top = parseFloat(scrollPaddingTop) || 0;
  const bottom = window.innerHeight - (parseFloat(scrollPaddingBottom) || 0);
  // 끝에 있던 패널을 집었다고 바로 움직이면 놀란다. 끝에서 멀어진 만큼만 끝으로 친다
  const far = { up: 0, down: 0 };
  const pull = (side: 'up' | 'down', away: number) => {
    far[side] = Math.max(far[side], away);
    return clamp((Math.min(far[side], ZONE) - away) / ZONE, 0, 1);
  };
  let before = performance.now();
  let frame = requestAnimationFrame(tick);
  function tick() {
    const now = performance.now();
    // 끝이 포인터에 닿으면 멈춘다. 더 가면 포인터가 놓을 곳을 벗어난다
    const { top: start, bottom: end } = within.getBoundingClientRect();
    const speed = (end > y() ? pull('down', bottom - y()) : 0) - (start < y() ? pull('up', y() - top) : 0);
    if (speed !== 0) window.scrollBy(0, (speed * SPEED * Math.min(now - before, 50)) / 1_000);
    before = now;
    frame = requestAnimationFrame(tick);
  }
  return () => cancelAnimationFrame(frame);
}

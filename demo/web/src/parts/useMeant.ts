import { useLayoutEffect, useRef, type KeyboardEvent, type MouseEvent } from 'react';

/** 화면이 바뀐 뒤 이만큼(ms) 안에 누른 것은 바뀌기 전의 화면을 보고 누른 것으로 본다 */
const SETTLE = 600;

/**
 * 이 줄을 보고 누른 것인지. clicks 는 잇따라 누른 횟수(MouseEvent.detail)이고 글자판으로 누르면 0 이다.
 * since 는 목록이 움직인 뒤 지난 시간(ms)이다.
 */
export const isMeant = (clicks: number, since: number) => clicks === 0 || (clicks === 1 && since >= SETTLE);

/**
 * 줄마다 취소 버튼이 있는 목록에서 쓴다. 한 줄이 사라지면 다음 줄의 버튼이 바로 그 자리로 올라오므로,
 * 두 번 누르면 다른 주문까지 취소된다. 그런 누름을 가려내는 함수를 준다. layout 은 줄의 자리가 바뀌면 달라지는 글자다.
 */
export function useMeant(layout: string): (e: MouseEvent) => boolean {
  const last = useRef({ layout, movedAt: -Infinity });
  useLayoutEffect(() => {
    if (last.current.layout !== layout) last.current = { layout, movedAt: performance.now() };
  }, [layout]);
  return (e) => isMeant(e.detail, e.timeStamp - last.current.movedAt);
}

/**
 * 적은 값을 고쳐 놓고 다시 누르게 하는 양식에서 쓴다. 버튼을 두 번 누르면 고친 값을 보기도 전에 그 값으로 나가기 때문이다.
 * 값을 고칠 때 fixed 를 부르고, 보내기 전에 unseen 을 묻는다.
 */
export function useFixed() {
  const at = useRef(-Infinity);
  return {
    fixed: () => {
      at.current = performance.now();
    },
    unseen(e: { timeStamp: number }) {
      const early = e.timeStamp - at.current < SETTLE;
      if (early) at.current = e.timeStamp; // 잇따라 누르는 동안에는 아직 고친 값을 보지 못했다
      return early;
    },
  };
}

/** Enter 를 누르고 있어도 한 번만 보낸다. 그대로 두면 글자판이 같은 양식을 1초에 열 번쯤 보낸다. form 의 onKeyDown 에 붙인다 */
export function noRepeat(e: KeyboardEvent) {
  if (e.key === 'Enter' && e.repeat) e.preventDefault();
}

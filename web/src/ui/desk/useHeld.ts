import { useRef, useState } from 'react';

/**
 * 끄는 동안의 값. 끌고 있지 않으면 null 이다.
 * 놓는 순간에는 아직 화면에 그리지 않은 마지막 움직임까지 알아야 해서, 그리는 값과 따로 최신 값을 둔다.
 */
export function useHeld<T>() {
  const [drawn, draw] = useState<T | null>(null);
  const latest = useRef<T | null>(null);
  function hold(next: T | null) {
    latest.current = next;
    draw(next);
  }
  return { drawn, latest, hold };
}

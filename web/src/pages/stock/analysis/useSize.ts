import { useLayoutEffect, useRef, useState, type RefObject } from 'react';

export interface Size {
  width: number;
  height: number;
}

/**
 * 요소의 크기. 그리기 전에 한 번 재고, 크기가 바뀔 때마다 다시 잰다.
 * 높이는 안에 든 것을 빼고 잰다. 안에 든 것만큼 길어지는 요소면 0 이다. 그러지 않으면 한 번 길어진 그림이 다시 줄지 않는다.
 */
export function useSize<T extends HTMLElement>(): [RefObject<T | null>, Size | null] {
  const ref = useRef<T>(null);
  const [size, setSize] = useState<Size | null>(null);
  useLayoutEffect(() => {
    const box = ref.current!;
    const measure = () => {
      const width = box.clientWidth;
      box.style.contain = 'size';
      const height = box.clientHeight;
      box.style.contain = '';
      setSize((prev) => (prev?.width === width && prev.height === height ? prev : { width, height }));
    };
    measure();
    const seen = new ResizeObserver(measure);
    seen.observe(box);
    return () => seen.disconnect();
  }, []);
  return [ref, size];
}

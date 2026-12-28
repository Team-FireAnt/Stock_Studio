import { useEffect, useRef, useState } from 'react';

/** 1초에 넘기는 봉의 수 */
export type Speed = '1' | '2' | '5';

export interface Player {
  /** 지금 장의 번호 */
  at: number;
  last: number;
  playing: boolean;
  speed: Speed;
  setSpeed: (speed: Speed) => void;
  /** 재생을 멈추고 그 장으로 간다 */
  go: (to: number) => void;
  toggle: () => void;
}

/** 글자를 쓰거나 고르는 칸, 열린 창. 키를 가로채지 않는다 */
const TYPING = 'input:not([type=radio]), select, textarea, [contenteditable=true], [role=dialog], [role=menu]';
/** 좌우 화살표를 스스로 쓰는 부품 */
const ARROWS = '[role=tablist], [role=radiogroup], [role=application], [role=separator]';

/** 하루의 장들을 앞뒤로 넘긴다. ←, → 로 한 봉씩, 스페이스로 재생하고 멈춘다 */
export function usePlayer(count: number, first: number): Player {
  const last = count - 1;
  const fit = (n: number) => Math.max(0, Math.min(last, n));
  const [at, setAt] = useState(() => fit(first));
  const [wanted, setWanted] = useState(false);
  const [speed, setSpeed] = useState<Speed>('1');
  const playing = wanted && at < last;

  useEffect(() => {
    if (!playing) return;
    const timer = setInterval(() => setAt((n) => Math.min(n + 1, last)), 1_000 / Number(speed));
    return () => clearInterval(timer);
  }, [playing, speed, last]);

  const go = (to: number) => {
    setWanted(false);
    setAt(fit(to));
  };
  const toggle = () => setWanted(!playing && at < last);

  // 탭이나 차트를 마우스로 누른 뒤에도 화살표는 봉을 넘긴다. Tab 키로 옮겨 간 부품에서는 그 부품이 화살표를 쓴다
  const byPointer = useRef(false);
  useEffect(() => {
    const onPointer = () => {
      byPointer.current = true;
    };
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Tab') byPointer.current = false;
      const on = e.target instanceof Element ? e.target : document.body;
      if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || on.closest(TYPING)) return;
      if (e.key === ' ') {
        if (on.closest('button, a, summary, label, [role=application]')) return;
        toggle();
      } else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        if (on.closest(ARROWS) && !byPointer.current) return;
        go(at + (e.key === 'ArrowLeft' ? -1 : 1));
      } else return;
      e.preventDefault();
      e.stopPropagation();
    }
    // 부품이 먼저 쓰기 전에 받으려고 내려가는 길에서 듣는다
    window.addEventListener('pointerdown', onPointer, true);
    window.addEventListener('keydown', onKey, true);
    return () => {
      window.removeEventListener('pointerdown', onPointer, true);
      window.removeEventListener('keydown', onKey, true);
    };
  });

  return { at, last, playing, speed, setSpeed, go, toggle };
}

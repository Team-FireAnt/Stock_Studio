import { useRef, type CSSProperties, type KeyboardEvent, type PointerEvent } from 'react';
import { clamp } from './number';
import styles from './Splitter.module.css';

export interface SplitterProps {
  /** 무엇의 크기를 바꾸는지. 화면 낭독기가 읽는다 */
  label: string;
  /** x 좌우로, y 위아래로 끈다 */
  axis: 'x' | 'y';
  /** 크기를 바꾸는 상자가 막대의 뒤(오른쪽, 아래)에 있는지 */
  after?: boolean;
  /** 값이 px 이 아니라 놓인 상자에 대한 % 인지 */
  percent?: boolean;
  value: number;
  limits: readonly [min: number, max: number];
  onChange: (value: number) => void;
  /** 두 번 누르면 처음 크기로 돌린다 */
  onReset: () => void;
  /** 끌기 시작했을 때와 놓았을 때. 화살표 키로 바꿀 때는 부르지 않는다 */
  onStart?: () => void;
  onEnd?: () => void;
  style?: CSSProperties;
}

/** 두 칸 사이를 끌어서 크기를 바꾸는 막대. 화살표 키로도 바뀐다 */
export function Splitter({
  label, axis, after, percent, value, limits: [min, max], onChange, onReset, onStart, onEnd, style,
}: SplitterProps) {
  const from = useRef<{ at: number; value: number; scale: number } | null>(null);
  const sign = after ? -1 : 1;
  const set = (next: number) => onChange(Math.round(clamp(next, min, max)));
  const pos = (e: PointerEvent) => (axis === 'x' ? e.pageX : e.pageY); // 끄는 도중에 화면을 내려도 맞다

  function grab(e: PointerEvent<HTMLDivElement>) {
    if (e.button !== 0) return;
    const box = e.currentTarget.parentElement!;
    const full = axis === 'x' ? box.clientWidth : box.clientHeight;
    e.currentTarget.setPointerCapture(e.pointerId);
    e.currentTarget.focus({ preventScroll: true });
    from.current = { at: pos(e), value, scale: percent ? 100 / full : 1 };
    onStart?.();
  }
  function move(e: PointerEvent) {
    const start = from.current;
    if (start) set(start.value + (pos(e) - start.at) * start.scale * sign);
  }
  function release() {
    from.current = null;
    onEnd?.();
  }
  function key(e: KeyboardEvent) {
    if (e.key === 'Enter') return onReset();
    const step = (percent ? 4 : 16) * sign;
    const [less, more] = axis === 'x' ? ['ArrowLeft', 'ArrowRight'] : ['ArrowUp', 'ArrowDown'];
    const next = { [less!]: value - step, [more!]: value + step, Home: min, End: max }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    set(next);
  }
  return (
    <div
      role="separator" tabIndex={0} aria-label={label} aria-orientation={axis === 'x' ? 'vertical' : 'horizontal'}
      aria-valuenow={Math.round(value)} aria-valuemin={Math.round(min)} aria-valuemax={Math.round(max)}
      title="끌어서 크기를 바꿔요. 두 번 누르면 처음 크기로 돌아가요."
      className={styles.splitter} data-axis={axis} style={style} onPointerDown={grab} onPointerMove={move}
      onLostPointerCapture={release} onDoubleClick={onReset} onKeyDown={key}
      onMouseDown={(e) => e.preventDefault()} // 사파리는 user-select 를 꺼도 끄는 동안 지나간 곳의 글자를 고른다
    />
  );
}

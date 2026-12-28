import { useLayoutEffect, useRef, type ReactNode } from 'react';
import { Icon } from '../Icon';
import styles from './Ghost.module.css';
import type { Held } from './track';

export interface GhostProps {
  at: Held;
  /** 끌고 있는 패널의 이름 */
  name: string;
  /** 놓으면 어디에 놓이는지 */
  children: ReactNode;
}

/** 이름표가 포인터의 위나 아래에 뜨는 데 드는 높이(px) */
const ROOM = 72;

/** 끄는 동안 포인터를 따라다니는 이름표. 손가락에 가리지 않게 손가락으로 끌 때는 위에 뜬다 */
export function Ghost({ at: { x, y, touch }, name, children }: GhostProps) {
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => ref.current!.showPopover(), []); // 위아래 띠와 옆 패널보다 위에 뜬다
  // 창의 끝에서는 안쪽으로 뻗어서 창 밖으로 나가지 않는다
  const above = touch ? y > ROOM : y > window.innerHeight - ROOM;
  const shift = `${(-100 * x) / window.innerWidth}% ${above ? 'calc(-100% - 28px)' : '18px'}`;
  return (
    <div ref={ref} popover="manual" aria-hidden className={styles.ghost} style={{ left: x, top: y, translate: shift }}>
      <Icon name="drag" />
      <strong>{name}</strong>
      <span>{children}</span>
    </div>
  );
}

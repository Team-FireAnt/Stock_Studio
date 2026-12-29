import type { CSSProperties } from 'react';
import styles from './NameMark.module.css';
import { firstLetter } from './words';

// 빨강, 파랑, 초록은 오름과 내림과 통과의 색이라 뺀다
const TONES = ['orange', 'yellow', 'teal', 'purple', 'pink', 'gray'];

function toneOf(name: string) {
  let hash = 0;
  for (const c of name) hash = (hash * 31 + c.codePointAt(0)!) >>> 0;
  return TONES[hash % TONES.length];
}

/** 이름의 첫 글자를 담은 동그라미. 색도 이름으로 정한다 */
export const NameMark = ({ name, small }: { name: string; small?: boolean }) => (
  <span
    aria-hidden className={styles.mark} data-small={small ? '' : undefined}
    style={{ '--tone': `var(--c-${toneOf(name)})` } as CSSProperties}
  >
    {firstLetter(name)}
  </span>
);

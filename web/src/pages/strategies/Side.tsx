import type { ReactNode } from 'react';
import { cx, Splitter } from '../../ui';
import { INITIAL, LIMITS, setLayout, useLayout } from './layout';
import styles from './Strategies.module.css';

export interface SideProps {
  /** 너비를 기억하는 이름 */
  of: 'listW' | 'chatW';
  label: string;
  /** 가운데의 오른쪽에 놓이는지 */
  after?: boolean;
  /** 좁은 화면에서는 너비를 꽉 채운다 */
  narrow: boolean;
  /** 감춰도 떠 있어서, 적던 말과 스크롤한 자리가 남는다 */
  shown: boolean;
  children: ReactNode;
}

/** 가운데 옆에 놓는 칸. 너비를 스스로 읽어서, 끄는 동안 안쪽은 다시 그리지 않는다 */
export function Side({ of, label, after, narrow, shown, children }: SideProps) {
  const width = useLayout(of);
  const bar = shown && !narrow && (
    <Splitter
      label={`${label} 칸의 너비`} axis="x" after={after} value={width} limits={LIMITS[of]}
      onChange={(next) => setLayout({ [of]: next })} onReset={() => setLayout({ [of]: INITIAL[of] })}
    />
  );
  return (
    <>
      {after && bar}
      <section
        aria-label={label} className={cx(styles.panel, after && styles.chat)} hidden={!shown}
        style={narrow ? undefined : { flex: `0 0 ${width}px` }}
      >
        {children}
      </section>
      {!after && bar}
    </>
  );
}

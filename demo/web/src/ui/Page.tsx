import type { ReactNode } from 'react';
import { cx } from './cx';
import styles from './Page.module.css';

export interface PageProps {
  /** 화면의 큰 제목. 화면마다 하나 */
  title: string;
  /** 제목을 눈에서만 감춘다. 차트처럼 첫 줄부터 내용이 와야 할 때 */
  hideTitle?: boolean;
  /** 제목 아래 한 문장 */
  sub?: ReactNode;
  actions?: ReactNode;
  /** 화면 높이를 꽉 채우고, 스크롤은 안쪽 상자가 맡는다. 차트와 편집기 화면 */
  fill?: boolean;
  className?: string;
  children?: ReactNode;
}

/** 화면 하나의 바깥 여백과 제목. 자식 사이는 16px 씩 띄운다 */
export function Page({ title, hideTitle, sub, actions, fill, className, children }: PageProps) {
  const head = (
    <div className={styles.titles}>
      <h1 className={hideTitle ? 'sr-only' : styles.title}>{title}</h1>
      {sub && <p className={styles.sub}>{sub}</p>}
    </div>
  );
  return (
    <div className={cx(styles.page, fill && styles.fill, className)}>
      {hideTitle && !sub && !actions ? (
        head
      ) : (
        <header className={styles.head}>
          {head}
          {actions && <div className={styles.actions}>{actions}</div>}
        </header>
      )}
      {children}
    </div>
  );
}

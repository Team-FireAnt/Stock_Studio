import { useId, type ComponentProps, type ReactNode } from 'react';
import { cx } from './cx';
import styles from './Panel.module.css';

export interface PanelProps extends Omit<ComponentProps<'section'>, 'title'> {
  title?: ReactNode;
  /** 제목 옆에 흐리게 붙는 짧은 설명. "10:31 기준" */
  sub?: ReactNode;
  /** 제목 줄 오른쪽에 놓는 버튼 */
  actions?: ReactNode;
  /** 안쪽 여백을 없앤다. 표나 차트가 양끝까지 닿아야 할 때 */
  flush?: boolean;
}

/** 화면을 나누는 흰 상자. 상자 하나에는 한 가지만 담는다 */
export function Panel({ title, sub, actions, flush, className, children, ...rest }: PanelProps) {
  const id = useId();
  return (
    <section
      aria-labelledby={title ? id : undefined} {...rest}
      className={cx(styles.panel, flush && styles.flush, className)}
    >
      {(title || actions) && (
        <header className={styles.head}>
          {title && (
            <h2 id={id} className={styles.title}>
              {title}
            </h2>
          )}
          {sub && <span className={styles.sub}>{sub}</span>}
          {actions && <div className={styles.actions}>{actions}</div>}
        </header>
      )}
      <div className={styles.body}>{children}</div>
    </section>
  );
}

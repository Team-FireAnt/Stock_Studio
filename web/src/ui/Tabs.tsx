import { useId, type KeyboardEvent, type ReactNode } from 'react';
import { NavLink, useLocation } from 'react-router';
import { cx } from './cx';
import styles from './Tabs.module.css';
import { useSelectedShown } from './useSelectedShown';

export interface TabsProps<T extends string> {
  /** 탭 묶음의 이름. 화면 낭독기가 읽는다 */
  label: string;
  value: T;
  onChange: (value: T) => void;
  tabs: readonly { value: T; label: string; count?: number }[];
  /** 지금 탭의 내용 */
  children?: ReactNode;
  className?: string;
}

/** 한 자리에서 내용을 바꿔 보는 탭. 좌우 화살표로 옮긴다. 주소가 바뀌는 탭은 LinkTabs 를 쓴다 */
export function Tabs<T extends string>({ label, value, onChange, tabs, children, className }: TabsProps<T>) {
  const id = useId();
  const list = useSelectedShown<HTMLDivElement>(value);
  const has = children !== undefined;

  function move(e: KeyboardEvent<HTMLDivElement>) {
    const at = tabs.findIndex((t) => t.value === value);
    const to = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: -1 }[e.key];
    const next = to === undefined ? undefined : tabs.at(to % tabs.length);
    if (!next) return;
    e.preventDefault();
    onChange(next.value);
    document.getElementById(`${id}-${next.value}`)?.focus();
  }

  return (
    <>
      <div ref={list} role="tablist" aria-label={label} className={cx(styles.list, className)} onKeyDown={move}>
        {tabs.map((t) => (
          <button
            key={t.value} type="button" role="tab" id={`${id}-${t.value}`} className={styles.tab}
            aria-selected={t.value === value} aria-controls={has ? `${id}-panel` : undefined}
            tabIndex={t.value === value ? 0 : -1} onClick={() => onChange(t.value)}
          >
            {t.label}
            {t.count !== undefined && <span className={styles.count}>{t.count}</span>}
          </button>
        ))}
      </div>
      {has && (
        <div role="tabpanel" id={`${id}-panel`} aria-labelledby={`${id}-${value}`}>
          {children}
        </div>
      )}
    </>
  );
}

export interface LinkTabsProps {
  label: string;
  /** end 는 주소가 정확히 같을 때만 고른 것으로 볼지. 첫 탭의 주소가 다른 탭 주소의 앞부분이면 켠다 */
  tabs: readonly { to: string; label: string; end?: boolean }[];
  className?: string;
}

/** 주소가 바뀌는 탭. 새 탭에서 열 수 있고 뒤로 가기가 된다. 스크롤 자리는 그대로 둔다 */
export function LinkTabs({ label, tabs, className }: LinkTabsProps) {
  const list = useSelectedShown<HTMLElement>(useLocation().pathname);
  return (
    <nav ref={list} aria-label={label} className={cx(styles.list, className)}>
      {tabs.map((t) => (
        <NavLink key={t.to} to={t.to} end={t.end} preventScrollReset className={styles.tab}>
          {t.label}
        </NavLink>
      ))}
    </nav>
  );
}

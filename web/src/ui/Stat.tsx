import type { ReactNode } from 'react';
import { cx } from './cx';
import { Help } from './Help';
import styles from './Stat.module.css';

export interface StatProps {
  label: string;
  /** 낱말의 뜻. 이름 옆 ⓘ 에 마우스를 올리거나 누르면 뜬다 */
  help?: string;
  children: ReactNode;
  /** 값 아래의 짧은 설명 */
  sub?: ReactNode;
  size?: 's' | 'm' | 'l';
  className?: string;
}

/** 이름과 숫자 한 쌍. 값의 크기는 s 15px, m 20px, l 26px */
export function Stat({ label, help, children, sub, size = 'm', className }: StatProps) {
  return (
    <div className={cx(styles.stat, className)}>
      <div className={styles.label}>
        {label}
        {help && <Help text={help} label={`${label} 설명`} />}
      </div>
      <div className={cx(styles.value, styles[size])}>{children}</div>
      {sub && <div className={styles.sub}>{sub}</div>}
    </div>
  );
}

export interface MeterProps {
  label: string;
  value: number;
  max: number;
  /** 오른쪽에 적는 글. "3 / 5종목" */
  text: ReactNode;
  /** 비우면 먹색. 한도에 가까우면 warn, 넘었으면 bad */
  tone?: 'on' | 'warn' | 'bad';
  className?: string;
}

/** 전체 가운데 얼마나 찼는지. 진행률이나 한도 사용량 */
export function Meter({ label, value, max, text, tone, className }: MeterProps) {
  const filled = max > 0 ? Math.max(0, Math.min(value / max, 1)) : 0;
  return (
    <div className={className}>
      <div className={styles.meterHead}>
        <span>{label}</span>
        <span>{text}</span>
      </div>
      <div
        role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={max} aria-valuenow={value}
        className={cx(styles.track, tone && styles[tone])}
      >
        <span style={{ width: `${filled * 100}%` }} />
      </div>
    </div>
  );
}

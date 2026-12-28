import { num, won } from '../../format';
import styles from './RangeBar.module.css';

export interface RangeBarProps {
  label: string;
  low: number | null;
  high: number | null;
  /** 지금 가격 */
  at: number | null;
}

/** 가장 쌌던 가격과 비쌌던 가격 사이에서 지금이 어디쯤인지 */
export function RangeBar({ label, low, high, at }: RangeBarProps) {
  if (low === null || high === null || at === null) return null;
  const spot = high > low ? Math.min(1, Math.max(0, (at - low) / (high - low))) : 0.5;
  return (
    <div className={styles.range} role="img" aria-label={`${label} ${won(low)}에서 ${won(high)} 사이, 지금 ${won(at)}`}>
      <span className={styles.label}>{label}</span>
      <span className={styles.low}>{num(low)}</span>
      <span className={styles.track}>
        <i style={{ left: `${spot * 100}%` }} />
      </span>
      <span>{num(high)}</span>
    </div>
  );
}

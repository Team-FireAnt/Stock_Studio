import type { CSSProperties } from 'react';
import { cx } from '../../ui';
import styles from './Columns.module.css';
import { wonText, type Point } from './finance';

/** 기간마다 막대 하나. 마지막 막대가 진하고, 적자는 0원 선 아래로 내려간다. 정확한 값은 표와 툴팁에 있다 */
export function Columns({ label, points }: { label: string; points: readonly Point[] }) {
  const top = Math.max(0, ...points.map((p) => p.amount));
  const bottom = Math.min(0, ...points.map((p) => p.amount));
  const span = top - bottom || 1;
  const all = points.map((p) => `${p.label} ${wonText(p.amount)}`);
  return (
    <div
      role="img" aria-label={`${label} 막대 차트. ${all.join(', ')}`} className={styles.columns}
      style={{ '--zero': `${(-bottom / span) * 100}%` } as CSSProperties}
    >
      {points.map(({ label: name, amount }, i) => {
        const [year, quarter] = name.split(' '); // "2025년" 또는 "25년 3분기"
        return (
          <div key={name} className={styles.column} data-tip={all[i]}>
            <div className={styles.plot}>
              <i
                className={cx(styles.bar, amount < 0 && styles.minus, i === points.length - 1 && styles.last)}
                style={{ height: `${(Math.abs(amount) / span) * 100}%` }}
              />
            </div>
            <span className={styles.name}>
              {quarter ?? year}
              {/* 해가 바뀌는 자리에만 해가 보인다 */}
              {quarter && (
                <small className={points[i - 1]?.label.startsWith(year!) ? styles.same : undefined}>{year}</small>
              )}
            </span>
          </div>
        );
      })}
    </div>
  );
}

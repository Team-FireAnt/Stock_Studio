import { useMemo, useState, type KeyboardEvent, type PointerEvent } from 'react';
import type { Epoch } from '../../api/types';
import { hm, kstEpoch, share } from '../../format';
import { clamp } from '../../ui/number';
import { strengthRange, strengthTicks } from './flow';
import styles from './StrengthChart.module.css';

const HOURS = ['09:00', '11:00', '13:00', '15:00'];

/** 하루 동안의 체결강도. 100% 선 위면 그때까지 산 체결이 더 많았다 */
export function StrengthChart({ day, points }: { day: string; points: [Epoch, number][] }) {
  const [at, setAt] = useState<number | null>(null); // 짚은 점의 번호
  const open = kstEpoch(day, '09:00');
  const length = kstEpoch(day, '15:30') - open;
  const [low, high] = useMemo(() => strengthRange(points), [points]);
  const x = (t: Epoch) => Math.min(100, ((t - open) / length) * 100);
  const y = (v: number) => ((high - v) / (high - low)) * 100;
  const ticks = strengthTicks(low, high);
  const line = points.map(([t, v]) => `${x(t).toFixed(2)},${y(v).toFixed(2)}`).join(' ');
  const shown = at === null ? undefined : points[at];

  const point = (e: PointerEvent<HTMLDivElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const t = open + ((e.clientX - box.left) / box.width) * length;
    let near = 0;
    points.forEach(([p], i) => {
      if (Math.abs(p - t) < Math.abs(points[near]![0] - t)) near = i;
    });
    setAt(near);
  };
  const step = (e: KeyboardEvent) => {
    const last = points.length - 1;
    const next = { ArrowLeft: (at ?? last + 1) - 1, ArrowRight: (at ?? last - 1) + 1, Home: 0, End: last }[e.key];
    if (next === undefined || last < 0) return;
    e.preventDefault();
    setAt(clamp(next, 0, last));
  };

  return (
    <div className={styles.chart}>
      <div
        className={styles.plot} tabIndex={0} role="application" aria-roledescription="차트"
        aria-label="하루 동안의 체결강도. 좌우 화살표로 시각을 옮겨요"
        onPointerMove={point} onPointerLeave={() => setAt(null)} onKeyDown={step} onBlur={() => setAt(null)}
      >
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden>
          {ticks.map((v) => <line key={v} className={styles.grid} x1="0" x2="100" y1={y(v)} y2={y(v)} />)}
          <line className={styles.base} x1="0" x2="100" y1={y(100)} y2={y(100)} />
          <polyline className={styles.line} points={line} />
        </svg>
        {[100, ...ticks].map((v) => (
          <span key={v} className={styles.tick} style={{ top: `${y(v)}%` }}>{`${v}%`}</span>
        ))}
        {shown && (
          <>
            <i className={styles.cross} style={{ left: `${x(shown[0])}%` }} />
            <i className={styles.dot} style={{ left: `${x(shown[0])}%`, top: `${Math.max(0, y(shown[1]))}%` }} />
            <span className={styles.tip} style={{ left: `${x(shown[0])}%` }} data-left={x(shown[0]) > 70 || undefined}>
              <strong>{share(shown[1])}</strong> {hm(shown[0])}
            </span>
          </>
        )}
        <p className="sr-only" aria-live="polite">{shown && `${hm(shown[0])} ${share(shown[1])}`}</p>
      </div>
      <div className={styles.hours} aria-hidden>
        {HOURS.map((h) => <span key={h} style={{ left: `${x(kstEpoch(day, h))}%` }}>{h}</span>)}
      </div>
    </div>
  );
}

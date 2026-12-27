import { useEffect, useId, useRef } from 'react';
import { longDay, pct } from '../../../format';
import { cx, dirClass } from '../../../ui';
import type { DayMove } from './days';
import styles from './DayPicker.module.css';

export interface DayPickerProps {
  moves: readonly DayMove[];
  /** 아직 정규장이 끝나지 않은 날 */
  running: string | null;
  value: string;
  onChange: (day: string) => void;
}

const HEIGHT = 64;
/** 날이 이보다 많으면 칸이 좁아서 등락률을 짧게 적는다 */
const ROOMY = 7;

/** 재생할 날 고르기. 막대는 종가까지의 등락, 가는 선은 장중에 오간 폭이다. 크게 움직인 날이 눈에 띈다. */
export function DayPicker({ moves, running, value, onChange }: DayPickerProps) {
  const name = useId();
  const chosen = useRef<HTMLLabelElement>(null);
  useEffect(() => {
    chosen.current?.scrollIntoView({ block: 'nearest', inline: 'nearest' }); // 좁은 화면에서는 옆으로 넘친다
  }, []);

  const top = Math.max(1, ...moves.map((m) => m.high ?? 0));
  const bottom = Math.min(-1, ...moves.map((m) => m.low ?? 0));
  const y = (v: number) => ((top - v) / (top - bottom)) * HEIGHT;
  return (
    <div role="radiogroup" aria-label="재생할 날" className={styles.days}>
      {moves.map(({ day, change, high, low }) => (
        <label key={day} ref={day === value ? chosen : undefined} className={cx(styles.day, dirClass(change))}>
          <input
            type="radio" className="sr-only" name={name} value={day} checked={day === value}
            onChange={() => onChange(day)}
            aria-label={`${longDay(day)}, ${change === null ? '시세 없음' : `${day === running ? '지금' : '종가'} ${pct(change)}, 장중 최고 ${pct(high)}`}`}
          />
          <svg aria-hidden viewBox={`0 0 12 ${HEIGHT}`} width="12" height={HEIGHT}>
            <path d={`M0 ${y(0)}h12`} className={styles.zero} />
            {high !== null && low !== null && <path d={`M6 ${y(high)}V${y(low)}`} className={styles.range} />}
            {change !== null && (
              <rect
                x="2" width="8" rx="1.5"
                y={Math.min(y(0), y(change))} height={Math.max(1, Math.abs(y(change) - y(0)))}
              />
            )}
          </svg>
          <span className={styles.change}>{moves.length > ROOMY ? pct(change, 1).replace('%', '') : pct(change)}</span>
          <span className={styles.date}>{Number(day.slice(5, 7))}.{Number(day.slice(8))}</span>
        </label>
      ))}
    </div>
  );
}

import { useId, useMemo, useState } from 'react';
import type { IndexCard } from '../../api/types';
import { hm, kstEpoch, pct } from '../../format';
import { cx, dirClass } from '../../ui';
import { dayPath, HEIGHT, MINUTES, pointAt, xOf, yOf, type Range } from './intraday';
import styles from './DayLine.module.css';

interface DayLineProps {
  item: IndexCard;
  /** 시세를 보여 주는 날 */
  day: string;
  range: Range;
}

/** 하루의 등락률 선. 0% 에 점선이 있고, 그 위는 오름 색, 아래는 내림 색이다. 마우스를 올리면 그때의 값을 보여 준다 */
export function DayLine({ item: { name, line }, day, range }: DayLineProps) {
  const id = useId();
  const openAt = kstEpoch(day, '09:00');
  const path = useMemo(() => dayPath(line, openAt, range), [line, openAt, range]);
  const [x, setX] = useState<number | null>(null);
  const last = line.at(-1);
  if (!last) return <p className={styles.none}>아직 체결이 없어요</p>;

  const [t, v] = (x === null ? undefined : pointAt(line, openAt, x)) ?? last;
  const zero = yOf(0, range);
  const values = line.map(([, value]) => value);
  const ends = `가장 낮을 때 ${pct(Math.min(...values))}, 가장 높을 때 ${pct(Math.max(...values))}`;
  const at = { left: `${(xOf(t, openAt) / MINUTES) * 100}%`, top: `${yOf(v, range)}%` };
  return (
    <div className={styles.line}>
      <div
        role="img" className={styles.plot}
        aria-label={`${name} ${hm(line[0]![0])}부터 ${hm(last[0])}까지. ${ends}`}
        onPointerMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          setX((e.clientX - box.left) / box.width);
        }}
        onPointerLeave={() => setX(null)}
      >
        <svg viewBox={`0 0 ${MINUTES} ${HEIGHT}`} preserveAspectRatio="none" fill="none">
          {([['up', 0, zero], ['down', zero, HEIGHT - zero]] as const).map(([side, y, height]) => (
            <g key={side} clipPath={`url(#${id}${side})`} className={cx(side, styles[side])}>
              <clipPath id={id + side}><rect y={y} width={MINUTES} height={height} /></clipPath>
              <path d={path.area} className={styles.area} />
              <path d={path.line} stroke="currentColor" strokeWidth={1.75} strokeLinejoin="round" />
            </g>
          ))}
          <path d={`M0 ${zero}H${MINUTES}`} stroke="var(--line-strong)" strokeDasharray="3 3" />
        </svg>
        <span aria-hidden className={styles.zero} style={{ top: `${zero}%` }}>0%</span>
        {x !== null && <span className={styles.rule} style={{ left: at.left }} />}
        <span className={cx(styles.dot, dirClass(v))} style={at} />
        {x !== null && (
          <span className={styles.read} data-side={x > 0.5 ? 'left' : 'right'}>
            {hm(t)} <b className={dirClass(v)}>{pct(v)}</b>
          </span>
        )}
      </div>
      <div aria-hidden className={styles.hours}><span>09:00</span><span>15:30</span></div>
    </div>
  );
}

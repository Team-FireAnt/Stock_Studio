import { cx } from './cx';
import { dirClass } from './Price';
import { sparkPath } from './spark';

export interface SparklineProps {
  /** 등락률처럼 0 이 기준인 값. 점선이 0 이다 */
  points: readonly number[];
  width?: number;
  height?: number;
  className?: string;
}

/** 오늘의 흐름을 보여 주는 작은 선. 색은 마지막 값의 오름과 내림을 따른다. 옆에 숫자가 있어야 하고, 화면 낭독기는 건너뛴다 */
export function Sparkline({ points, width = 80, height = 28, className }: SparklineProps) {
  const { line, zero } = sparkPath(points, width, height);
  return (
    <svg
      aria-hidden width={width} height={height} viewBox={`0 0 ${width} ${height}`} fill="none"
      className={cx(dirClass(points.at(-1)), className)} style={{ display: 'inline-block', verticalAlign: 'middle' }}
    >
      <path d={`M0 ${zero.toFixed(1)}H${width}`} stroke="var(--line-strong)" strokeDasharray="2 3" />
      <path d={line} stroke="currentColor" strokeWidth={1.5} strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

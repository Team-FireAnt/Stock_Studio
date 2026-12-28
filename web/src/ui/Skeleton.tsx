import type { CSSProperties } from 'react';
import { cx } from './cx';
import styles from './Skeleton.module.css';

export interface SkeletonProps {
  width?: CSSProperties['width'];
  height?: CSSProperties['height'];
  /** 동그란 자리 */
  round?: boolean;
  className?: string;
}

/** 값을 읽는 동안 그 자리를 지키는 회색 막대. 들어올 것과 같은 크기로 놓는다 */
export function Skeleton({ width = '100%', height = 16, round, className }: SkeletonProps) {
  return <span aria-hidden className={cx(styles.bone, round && styles.round, className)} style={{ width, height }} />;
}

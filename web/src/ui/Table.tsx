import type { ComponentProps } from 'react';
import { cx } from './cx';
import { Icon } from './Icon';
import { Skeleton } from './Skeleton';
import type { SortDir } from './sort';
import styles from './Table.module.css';

export interface TableProps extends ComponentProps<'table'> {
  /** 표의 이름. 화면 낭독기가 읽는다 */
  label: string;
  /** 줄 높이를 줄인다. 체결이나 주문처럼 줄이 많은 표 */
  dense?: boolean;
  /** 화면을 내려도 머리 줄이 상단 메뉴 아래에 붙어 있다 */
  sticky?: boolean;
  /** 마우스를 올린 줄의 바탕을 바꾼다. 줄을 누를 수 있는 표에만 켠다 */
  hover?: boolean;
}

/** 표의 바탕. 화면이 표보다 좁으면 표만 옆으로 스크롤된다 */
export function Table({ label, dense, sticky, hover, className, ...rest }: TableProps) {
  return (
    <div className={cx(styles.scroll, sticky && styles.sticky)}>
      <table
        aria-label={label} {...rest}
        className={cx(styles.table, dense && styles.dense, hover && styles.hover, className)}
      />
    </div>
  );
}

export interface ThProps extends ComponentProps<'th'> {
  /** 숫자 열. 오른쪽에 맞춘다 */
  num?: boolean;
  /** 지금 이 열로 정렬했으면 방향, 아니면 null */
  sort?: SortDir | null;
  /** 주면 머리를 눌러 정렬할 수 있다 */
  onSort?: () => void;
}

export function Th({ num, sort, onSort, className, children, ...rest }: ThProps) {
  return (
    <th
      scope="col" {...rest} className={cx(num && styles.num, className)}
      aria-sort={sort ? (sort === 'asc' ? 'ascending' : 'descending') : undefined}
    >
      {onSort ? (
        <button type="button" className={styles.sort} data-on={sort ?? undefined} onClick={onSort}>
          {children}
          <Icon name={sort === 'asc' ? 'chevron-up' : 'chevron-down'} size={14} />
        </button>
      ) : (
        children
      )}
    </th>
  );
}

/** num 을 켜면 숫자 칸이라 오른쪽에 맞춘다 */
export function Td({ num, className, ...rest }: ComponentProps<'td'> & { num?: boolean }) {
  return <td {...rest} className={cx(num && styles.num, className)} />;
}

/** 표를 읽는 동안 넣는 줄. 진짜 줄과 높이가 같아서 값이 들어와도 화면이 움직이지 않는다. tbody 안에 둔다 */
export function SkeletonRows({ rows, cols }: { rows: number; cols: number }) {
  return Array.from({ length: rows }, (_, r) => (
    <tr key={r} aria-hidden>
      {Array.from({ length: cols }, (_, c) => (
        <td key={c}>
          <Skeleton width={c === 0 ? '70%' : '55%'} height={14} className={c === 0 ? undefined : styles.end} />
        </td>
      ))}
    </tr>
  ));
}

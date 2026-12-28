import type { ReactNode } from 'react';
import { Link } from 'react-router';
import type { StockRef } from '../api/types';
import { Change, IconButton, Price, Skeleton, StockMark } from '../ui';
import styles from './DockParts.module.css';

export interface DockPanelProps {
  close: () => void;
}

interface FrameProps extends DockPanelProps {
  title: string;
  /** 제목 옆의 버튼 */
  actions?: ReactNode;
  children: ReactNode;
}

/** 패널의 제목 줄과, 그 아래에서 따로 스크롤되는 내용 */
export function DockPanel({ title, actions, close, children }: FrameProps) {
  return (
    <>
      <header className={styles.head}>
        <h2>{title}</h2>
        {actions}
        <IconButton icon="close" label="닫기" size="s" className={styles.close} onClick={close} />
      </header>
      <div className={styles.body}>{children}</div>
    </>
  );
}

export interface DockRowProps {
  stock: Pick<StockRef, 'symbol' | 'name'>;
  /** 이름 아래의 글. 비우면 이름만 */
  sub?: string;
  /** 오른쪽 위의 금액과 아래의 등락률 */
  amount: number | null;
  pct: number | null;
  /** 링크 옆에 따로 누르는 버튼 */
  action?: ReactNode;
}

export function DockRow({ stock, sub, amount, pct, action }: DockRowProps) {
  return (
    <li className={styles.row}>
      <Link to={`/stock/${stock.symbol}`} className={styles.stock}>
        <StockMark stock={stock} size={34} />
        <span className={styles.names}>
          <strong className="ellipsis">{stock.name}</strong>
          {sub && <span>{sub}</span>}
        </span>
        <span className={styles.numbers}>
          <Price value={amount} flash />
          <Change pct={pct} />
        </span>
      </Link>
      {action}
    </li>
  );
}

export const DockBones = ({ rows = 6 }: { rows?: number }) => (
  <ul aria-hidden>
    {Array.from({ length: rows }, (_, i) => (
      <li key={i} className={styles.bone}>
        <Skeleton round width={34} height={34} />
        <Skeleton width={92} />
        <Skeleton width={64} className={styles.boneEnd} />
      </li>
    ))}
  </ul>
);

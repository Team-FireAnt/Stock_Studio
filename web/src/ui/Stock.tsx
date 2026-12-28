import type { CSSProperties, ReactNode } from 'react';
import { Link } from 'react-router';
import type { StockRef } from '../api/types';
import { toggleWatch, useWatched } from '../state/watchlist';
import { IconButton, type IconButtonProps } from './Button';
import { cx } from './cx';
import styles from './Stock.module.css';

// 빨강, 파랑, 초록은 오름과 내림과 통과의 색이라 뺀다
const TONES = ['orange', 'yellow', 'teal', 'purple', 'pink', 'gray'];

function toneOf(symbol: string) {
  let hash = 0;
  for (const c of symbol) hash = (hash * 31 + c.charCodeAt(0)) >>> 0;
  return TONES[hash % TONES.length];
}

/** 종목 이름의 첫 글자를 담은 동그라미. 회사 로고가 아니고, 색은 종목 코드로 정해져 언제나 같다 */
export function StockMark({ stock, size = 32 }: { stock: Pick<StockRef, 'symbol' | 'name'>; size?: number }) {
  const style = {
    '--tone': `var(--c-${toneOf(stock.symbol)})`,
    width: size,
    height: size,
    fontSize: Math.max(11, Math.round(size * 0.42)),
  } as CSSProperties;
  return (
    <span aria-hidden className={styles.mark} style={style}>
      {stock.name.slice(0, 1)}
    </span>
  );
}

export interface StockLinkProps {
  stock: Pick<StockRef, 'symbol' | 'name'>;
  /** 이름 아래에 흐리게 붙는 글. 비우면 이름만 */
  sub?: ReactNode;
  /** 동그라미의 크기. 0 이면 이름만 */
  mark?: number;
  className?: string;
}

/** 종목 화면으로 가는 링크. 종목 이름이 나오는 모든 자리에 쓴다 */
export function StockLink({ stock, sub, mark = 32, className }: StockLinkProps) {
  return (
    <Link to={`/stock/${stock.symbol}`} className={cx(styles.link, className)}>
      {mark > 0 && <StockMark stock={stock} size={mark} />}
      <span className={styles.names}>
        <span className={cx(styles.name, 'ellipsis')}>{stock.name}</span>
        {sub && <span className={cx(styles.sub, 'ellipsis')}>{sub}</span>}
      </span>
    </Link>
  );
}

export interface WatchButtonProps {
  stock: StockRef;
  size?: IconButtonProps['size'];
  className?: string;
}

/** 관심 종목에 넣고 빼는 별. 어디에 두어도 서로 맞춰 바뀐다 */
export function WatchButton({ stock, size = 's', className }: WatchButtonProps) {
  const on = useWatched(stock.symbol);
  const act = on ? '관심 종목에서 빼기' : '관심 종목에 넣기';
  return (
    <IconButton
      icon={on ? 'star-fill' : 'star'} label={`${stock.name} ${act}`} tip={act} size={size}
      className={cx(styles.star, on && styles.starred, className)} onClick={() => toggleWatch(stock)}
    />
  );
}

import type { ReactNode } from 'react';
import { Link } from 'react-router';
import type { SearchItem, StockRef } from '../api/types';
import { Change, MARKET, Price, StockMark, WatchButton } from '../ui';
import styles from './Search.module.css';

interface ChoiceProps {
  stock: StockRef;
  /** 종목 화면으로 가지 않고 고르기만 하는 창인지 */
  pick: boolean;
  choose: (stock: StockRef) => void;
  disabled?: boolean;
  className?: string;
  children: ReactNode;
}

/** 누르면 그 종목을 고른다. 종목 화면으로 가는 창에서는 진짜 링크라서 새 탭으로도 열린다 */
export function SearchChoice({ stock, pick, choose, disabled, className, children }: ChoiceProps) {
  if (pick)
    return (
      <button type="button" data-row={!disabled || undefined} className={className} disabled={disabled} onClick={() => choose(stock)}>
        {children}
      </button>
    );
  return (
    <Link
      to={`/stock/${stock.symbol}`} data-row className={className}
      onClick={(e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey) return; // 새 탭으로 열 때는 이 창을 그대로 둔다
        e.preventDefault();
        choose(stock);
      }}
    >
      {children}
    </Link>
  );
}

interface RowProps extends Pick<ChoiceProps, 'pick' | 'choose' | 'disabled'> {
  item: SearchItem;
  /** 입력 칸에서 Enter 를 누르면 골라지는 줄인지 */
  first?: boolean;
}

export function SearchRow({ item, first, pick, choose, disabled }: RowProps) {
  return (
    <li className={styles.row} data-first={first || undefined}>
      <SearchChoice stock={item} pick={pick} choose={choose} disabled={disabled} className={styles.choice}>
        <StockMark stock={item} size={36} />
        <span className={styles.names}>
          <strong className="ellipsis">{item.name}</strong>
          <span>
            {item.symbol} · {MARKET[item.market]}
          </span>
        </span>
        <span className={styles.numbers}>
          {item.has_data ? (
            <>
              <Price value={item.price} />
              <Change pct={item.change_pct} />
            </>
          ) : (
            <span className={styles.none}>시세 없음</span>
          )}
        </span>
      </SearchChoice>
      {!pick && <WatchButton stock={item} size="m" />}
    </li>
  );
}

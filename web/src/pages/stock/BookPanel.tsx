import { useMemo } from 'react';
import type { StockDetail } from '../../api/types';
import { OrderBook, useBookTime } from '../../parts/OrderBook';
import { useHas } from '../../state/status';
import { Loaded, Panel, Skeleton } from '../../ui';
import styles from './BookPanel.module.css';
import { useBook } from './useBook';

export interface BookPanelProps {
  stock: StockDetail;
  /** 주면 줄을 눌러 그 가격을 고른다 */
  onPick?: (price: number) => void;
}

export function BookPanel({ stock, onPick }: BookPanelProps) {
  const book = useBook(stock.symbol);
  const time = useBookTime(book.data);
  const known = useHas('book');
  // 호가가 없으면 호가와 함께 온 가격도 없다. 정규장 밖에서는 마지막으로 체결된 가격의 줄에 현재가 상자를 둔다
  const quote = useMemo(
    () => (book.data ? stock : { ...stock, price: stock.off_hours?.price ?? stock.price }),
    [book.data, stock],
  );
  return (
    <Panel flush title="호가" sub={known ? time : '수량 데이터 없음'} className={styles.panel}>
      <Loaded from={book} skeleton={<BookBones />}>
        {(data) => <OrderBook book={data} quote={quote} onPick={onPick} />}
      </Loaded>
    </Panel>
  );
}

/** 호가를 읽는 동안 */
export const BookBones = () => (
  <div className={styles.bones}>
    {Array.from({ length: 20 }, (_, i) => <Skeleton key={i} height={14} />)}
  </div>
);

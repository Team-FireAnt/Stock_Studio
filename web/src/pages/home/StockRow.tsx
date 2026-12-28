import { memo } from 'react';
import type { RankRow, RankSort } from '../../api/types';
import { useHas } from '../../state/status';
import { cx, Change, IconButton, MARKET, Price, Skeleton, Sparkline, StockLink, Td, WatchButton } from '../../ui';
import { metricOf } from './metric';
import { useQuote } from './quotes';
import { Reason } from './Reason';
import { RowDetail } from './RowDetail';
import styles from './StockRow.module.css';

/** 열의 수. 펼친 내용이 이만큼을 차지한다 */
const COLUMNS = 9;
/** 서버는 이만큼(%) 움직인 종목에서만 함께 있던 일을 찾는다. 덜 움직인 종목의 빈칸을 "없다"고 적지 않으려고 안다 */
const LOOKED_PCT = 2;
const LIMIT = { upper: '상한가', lower: '하한가' };

interface StockRowProps {
  row: RankRow;
  /** 순서가 뜻이 없는 목록이면 null */
  rank: number | null;
  sort: RankSort;
  open: boolean;
  onToggle: (symbol: string, open: boolean) => void;
}

/** 순위 표의 한 줄. 가격은 실시간으로 바뀌고, 누르면 그 자리에서 아래로 펼쳐진다 */
export const StockRow = memo(function StockRow({ row, rank, sort, open, onToggle }: StockRowProps) {
  const quote = useQuote(row);
  const known = useHas('filings');
  const { symbol, name, market, reason } = row;
  const metric = metricOf(sort);
  const detail = `detail-${symbol}`;
  return (
    <>
      <tr
        data-symbol={symbol} data-open={open || undefined} className={styles.row}
        onClick={(e) => {
          // 이름과 별과 뉴스는 저마다 하는 일이 있고, 글자를 끌어 고른 것은 누른 것이 아니다
          if ((e.target as Element).closest('a, button') || getSelection()?.toString()) return;
          onToggle(symbol, !open);
        }}
      >
        <td className={styles.star}><WatchButton stock={row} /></td>
        <td className={styles.rank}>{rank}</td>
        <td role="rowheader" className={styles.stock}>
          <StockLink
            stock={row}
            sub={
              <>
                <span className={styles.wide}>{MARKET[market]} {symbol}</span>
                <span className={styles.small}>{metric.label} {metric.text(quote, row)}</span>
              </>
            }
          />
        </td>
        <Td num className={styles.price}><Price value={quote.price} flash /></Td>
        <Td num className={styles.change}>
          <Change pct={quote.change_pct} />
          {quote.limit && <small className={quote.limit === 'upper' ? 'up' : 'down'}>{LIMIT[quote.limit]}</small>}
        </Td>
        <Td num className={styles.metric}>{metric.text(quote, row)}</Td>
        <td className={styles.flow}><Sparkline points={row.spark} /></td>
        <td className={styles.reason}>
          {reason ? <Reason reason={reason} symbol={symbol} />
            : !known ? <span className={styles.nothing}>공시·뉴스 데이터 없음</span>
            : Math.abs(row.change_pct ?? 0) >= LOOKED_PCT && <span className={styles.nothing}>찾은 일 없음</span>}
        </td>
        <td className={styles.more}>
          <IconButton
            icon="chevron-down" size="s" label={open ? `${name} 접기` : `${name} 펼치기`}
            aria-expanded={open} aria-controls={open ? detail : undefined} onClick={() => onToggle(symbol, !open)}
          />
        </td>
      </tr>
      {open && (
        <tr id={detail} className={styles.detail}>
          <td colSpan={COLUMNS}><div className={styles.fold}><div><RowDetail row={row} /></div></div></td>
        </tr>
      )}
    </>
  );
});

/** 순위를 처음 읽는 동안의 줄 */
export const BoneRow = () => (
  <tr aria-hidden className={cx(styles.row, styles.bone)}>
    <td className={styles.star}><Skeleton width={18} height={18} round /></td>
    <td className={styles.rank}><Skeleton width={16} height={14} /></td>
    <td className={styles.stock}>
      <span><Skeleton width={32} height={32} round /><Skeleton width={96} height={16} /></span>
    </td>
    <td className={styles.price}><Skeleton width={68} height={16} /></td>
    <td className={styles.change}><Skeleton width={52} height={16} /></td>
    <td className={styles.metric}><Skeleton width={56} height={16} /></td>
    <td className={styles.flow}><Skeleton width={80} height={24} /></td>
    <td className={styles.reason}><Skeleton width="60%" height={14} /></td>
    <td className={styles.more} />
  </tr>
);

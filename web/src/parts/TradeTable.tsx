import type { MouseEvent, ReactNode } from 'react';
import type { Trade } from '../api/types';
import { num, pct, signedWon } from '../format';
import { Button, cx, dirClass, Empty, StockLink, Table, Td, Th, useSort } from '../ui';
import { averagePrice, clockFor, EXIT } from './trades';
import styles from './TradeTable.module.css';

export interface TradeTableProps {
  trades: readonly Trade[];
  /** 주면 줄마다 디버깅 버튼이 나온다 */
  onDebug?: (trade: Trade) => void;
  /** 고른 거래의 번호 */
  selected?: number | null;
  /** 주면 줄을 눌러 거래를 고른다 */
  onSelect?: (trade: Trade) => void;
  /** 거래가 없을 때 표 대신 보여 줄 것 */
  empty?: ReactNode;
}

/** 거래 목록. 손익은 수수료와 세금을 뺀 값이고, 머리를 눌러 정렬한다 */
export function TradeTable({ trades, onDebug, selected = null, onSelect, empty }: TradeTableProps) {
  const { sorted, th } = useSort(trades, {
    no: (t) => t.no,
    name: (t) => t.name,
    buy: (t) => t.buy_t,
    sell: (t) => t.sell_t,
    exit: (t) => EXIT[t.exit],
    quantity: (t) => t.quantity,
    pnl: (t) => t.pnl,
    market: (t) => t.market_buy_pct,
  });
  if (trades.length === 0) return empty ?? <Empty title="아직 거래가 없어요" />;
  const clock = clockFor(trades);

  const market = trades.some((t) => t.market_buy_pct !== null); // 지수가 없는 시세면 모든 줄이 비어 있다
  /** 줄 안의 링크와 버튼은 저마다 하는 일이 있다 */
  const pick = (trade: Trade) => (e: MouseEvent) => {
    if (!(e.target as Element).closest('a, button')) onSelect?.(trade);
  };

  return (
    <Table label="거래 목록" className={styles.table}>
      <thead>
        <tr>
          <Th {...th('no')}>번호</Th>
          <Th {...th('name')}>종목</Th>
          <Th num {...th('buy')}>산 가격</Th>
          <Th num {...th('sell')}>판 가격</Th>
          <Th {...th('exit')}>판 방법</Th>
          <Th num {...th('quantity')} className={styles.quantity}>수량</Th>
          <Th num {...th('pnl')}>손익</Th>
          {market && <Th num {...th('market')} data-tip="그 종목이 속한 시장이 전날보다 얼마나 오르내렸는지예요">시장</Th>}
          {onDebug && <Th aria-label="디버깅" className={styles.act} />}
        </tr>
      </thead>
      <tbody className={onSelect && styles.pick}>
        {sorted.map((t) => (
          <tr key={t.no} aria-current={t.no === selected || undefined} onClick={onSelect && pick(t)}>
            <Td className={styles.no}>
              {onSelect ? (
                <button type="button" aria-label={`${t.no}번 거래 고르기`} onClick={() => onSelect(t)}>{t.no}</button>
              ) : (
                t.no
              )}
            </Td>
            <Td>
              <StockLink stock={t} mark={0} />
            </Td>
            <Td num>
              {averagePrice(t.buy_price)}
              <span className={styles.second}>{clock(t.buy_t)}</span>
            </Td>
            <Td num>
              {averagePrice(t.sell_price)}
              {t.sell_t !== null && <span className={styles.second}>{clock(t.sell_t)}</span>}
            </Td>
            <Td>{EXIT[t.exit]}</Td>
            <Td num className={styles.quantity}>{num(t.quantity)}주</Td>
            <Td num className={cx(styles.pnl, dirClass(t.pnl))}>
              {signedWon(t.pnl)}
              <span className={styles.second}>{pct(t.pnl_pct)}</span>
            </Td>
            {market && (
              <Td num className={styles.market}>
                <i>살 때</i>
                {pct(t.market_buy_pct)}
                {t.sell_t !== null && (
                  <span className={styles.second}>
                    <i>팔 때</i>
                    {pct(t.market_sell_pct)}
                  </span>
                )}
              </Td>
            )}
            {onDebug && (
              <Td num className={styles.act}>
                <Button size="s" aria-label={`${t.no}번 거래 디버깅`} onClick={() => onDebug(t)}>디버깅</Button>
              </Td>
            )}
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

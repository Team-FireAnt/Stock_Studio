import { useEffect, useMemo, useRef, type ReactNode } from 'react';
import type { Order } from '../api/types';
import { hms, kst, mdhm, num, pct, signedWon, won } from '../format';
import { Button, Chip, cx, dirClass, Empty, Help, StockLink, Table, Td, Th } from '../ui';
import { awaiting, conditionOf, newestFirst, reasonOf, SIDE, stateOf } from './orders';
import marks from './orders.module.css';
import { averagePrice } from './trades';
import styles from './OrderTable.module.css';
import { useMeant } from './useMeant';

export interface OrderTableProps {
  /** 순서는 상관없다. 최신 주문이 위로 온다 */
  orders: readonly Order[];
  /** 주면 체결이나 조건을 기다리는 주문에 취소 버튼이 나온다 */
  onCancel?: (order: Order) => void;
  /** 주면 이유를 눌러 그 주문을 낸 코드의 줄로 간다 */
  onLine?: (line: number) => void;
  /** 고른 주문의 번호. 그 줄이 보이는 자리까지 스크롤한다 */
  selected?: number | null;
  /** 주문이 없을 때 표 대신 보여 줄 것 */
  empty?: ReactNode;
}

/** 주문과 체결 내역. 다 체결되지 않은 주문은 상태와 서버가 적은 까닭이 함께 보인다 */
export function OrderTable({ orders, onCancel, onLine, selected = null, empty }: OrderTableProps) {
  const rows = useMemo(() => newestFirst(orders), [orders]);
  const meant = useMeant(rows.map((o) => o.id).join());
  const chosen = useRef<HTMLTableRowElement>(null);
  useEffect(() => {
    if (selected !== null) chosen.current?.scrollIntoView({ block: 'nearest' });
  }, [selected]);

  if (rows.length === 0) return empty ?? <Empty title="주문이 없어요" />;
  const clock = new Set(rows.map((o) => kst(o.t).day)).size > 1 ? mdhm : hms;

  return (
    <Table label="주문과 체결 내역" className={styles.table}>
      <thead>
        <tr>
          <Th>시각</Th>
          <Th>종목</Th>
          <Th>구분</Th>
          <Th num><Help plain text="체결된 수량과 주문한 수량이에요">체결 / 주문</Help></Th>
          <Th num><Help plain text="여러 번에 나눠 체결됐으면 평균 가격이에요">체결 가격</Help></Th>
          <Th>이유</Th>
          <Th>상태</Th>
          <Th num>손익</Th>
          <Th num className={styles.cost}>수수료와 세금</Th>
          {onCancel && <Th aria-label="취소" />}
        </tr>
      </thead>
      <tbody>
        {rows.map((o) => (
          <tr
            key={o.id} ref={o.id === selected ? chosen : undefined}
            data-status={o.status} aria-current={o.id === selected || undefined}
          >
            <Td className={styles.time}>{clock(o.t)}</Td>
            <Td>
              <StockLink stock={o} mark={0} />
              {o.run_id !== null && o.run_name && <span className={cx(styles.second, 'ellipsis')}>{o.run_name}</span>}
            </Td>
            <Td>
              <span className={cx(marks.side, styles.side)} data-side={o.side}>{SIDE[o.side]}</span>
            </Td>
            <Td num>
              <b>{num(o.filled)}</b> / {num(o.quantity)}주
            </Td>
            <Td num>
              {averagePrice(o.avg_price)}
              <span className={styles.second}>
                {o.limit_price === null ? '시장가' : `${num(o.limit_price)} ${o.side === 'buy' ? '이하' : '이상'}`}
              </span>
            </Td>
            <Td className={styles.why}>
              <Reason order={o} onLine={onLine} />
            </Td>
            <Td>
              <Status order={o} />
            </Td>
            <Td num className={cx(styles.pnl, dirClass(o.pnl))}>
              {o.pnl !== null && signedWon(o.pnl)}
              {o.pnl_pct !== null && <span className={styles.second}>{pct(o.pnl_pct)}</span>}
            </Td>
            <Td num className={styles.cost}>
              {o.filled > 0 && won(o.fee + o.tax)}
              {o.tax > 0 && <span className={styles.second}>세금 {won(o.tax)}</span>}
            </Td>
            {onCancel && (
              <Td num>
                {o.status === 'open' && (
                  <Button size="s" aria-label={`${o.name} 주문 취소`} onClick={(e) => meant(e) && onCancel(o)}>취소</Button>
                )}
              </Td>
            )}
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

function Reason({ order, onLine }: { order: Order; onLine?: (line: number) => void }) {
  const { line, note, status, trigger } = order;
  const reason = reasonOf(order);
  // 조건이 맞아 나간 주문의 까닭에는 서버가 조건도 적는다. 막혔거나 거둔 주문의 까닭에는 없다
  const told = trigger?.t != null && (status === 'open' || status === 'filled');
  const condition = trigger && !told ? conditionOf(trigger) : null;
  return (
    <>
      {onLine && line !== null ? (
        <button type="button" className={styles.line} data-tip={`코드 ${line}번째 줄 보기`} onClick={() => onLine(line)}>
          {reason}
        </button>
      ) : (
        reason
      )}
      {condition && <span className={styles.second}>{condition} 주문</span>}
      {!awaiting(order) && note && <span className={styles.second}>{note}</span>}
    </>
  );
}

/** 다 체결된 주문은 조용히 적고, 그렇지 않은 주문만 눈에 띄게 한다 */
function Status({ order }: { order: Order }) {
  const { status } = order;
  if (status === 'filled') return stateOf(order);
  const tone = { open: undefined, partial: 'warn', cancelled: undefined, rejected: 'bad' } as const;
  const icon = awaiting(order) ? 'eye' : status === 'open' ? 'clock' : undefined;
  return <Chip tone={tone[status]} icon={icon}>{stateOf(order)}</Chip>;
}

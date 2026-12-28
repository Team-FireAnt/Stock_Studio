import { useMemo } from 'react';
import type { Order, RunEvent } from '../../api/types';
import { hms, signedWon } from '../../format';
import { cx, dirClass, Empty, Icon, Panel, type IconName } from '../../ui';
import styles from './Journal.module.css';
import { profitsOf } from './profits';

export interface JournalProps {
  events: readonly RunEvent[];
  /** 판 것 옆에 손익을 적는 데 쓴다 */
  orders: readonly Order[];
  /** 주문에서 생긴 일을 누르면 그 주문을 보여 준다 */
  onOrder: (id: number) => void;
}

const ICON: Partial<Record<RunEvent['level'], IconName>> = { warn: 'info', bad: 'warning' };

/** 전략의 판단: 언제 무엇을 했고 왜 그랬는지. 최신이 위에 온다. */
export function Journal({ events, orders, onOrder }: JournalProps) {
  const profits = useMemo(() => profitsOf(events, orders), [events, orders]);
  return (
    <Panel title="전략의 판단" flush className={styles.panel}>
      {events.length === 0 ? (
        <Empty title="판단한 것이 없어요" text="사고팔거나 알린 일이 여기에 쌓여요." />
      ) : (
        <ol className={styles.list} tabIndex={0} aria-label="전략의 판단">
          {events.toReversed().map((e) => {
            const pnl = profits.get(e.seq);
            const level = e.kind === 'fill' ? 'info' : e.level; // 손해 보고 판 것은 잘못된 일이 아니다. 손익이 말해 준다
            const icon = ICON[level];
            return (
              <li key={e.seq} data-level={level} className={cx(e.kind === 'fill' && styles.fill)}>
                <time>{hms(e.t)}</time>
                {icon && <Icon name={icon} size={16} label={level === 'bad' ? '문제' : '알림'} />}
                <p>
                  {e.order_id === null ? (
                    e.text
                  ) : (
                    <button type="button" onClick={() => onOrder(e.order_id!)}>{e.text}</button>
                  )}
                  {pnl !== undefined && <b className={dirClass(pnl)}> {signedWon(pnl)}</b>}
                </p>
              </li>
            );
          })}
        </ol>
      )}
    </Panel>
  );
}

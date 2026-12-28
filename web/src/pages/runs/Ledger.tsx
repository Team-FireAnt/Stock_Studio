import type { Run } from '../../api/types';
import { OrderTable } from '../../parts/OrderTable';
import { TradeTable } from '../../parts/TradeTable';
import { Empty, Panel, Tabs } from '../../ui';
import { Holdings } from './Holdings';
import styles from './Ledger.module.css';
import { holdingsOf } from './profits';

export type LedgerTab = 'orders' | 'holdings' | 'trades';

export interface LedgerProps {
  run: Run;
  tab: LedgerTab;
  onTab: (tab: LedgerTab) => void;
  /** 전략의 판단에서 고른 주문 */
  order: number | null;
  onLine: (line: number) => void;
}

/** 이 실행이 사고판 기록과 갖고 있는 것 */
export function Ledger({ run, tab, onTab, order, onLine }: LedgerProps) {
  const buys = run.symbols.some((s) => s.role === 'trade');
  const held = holdingsOf(run);
  return (
    <Panel flush aria-label="거래 기록" className={styles.panel}>
      <Tabs
        label="거래 기록" value={tab} onChange={onTab} className={styles.tabs}
        tabs={[
          { value: 'orders', label: '주문·체결', count: run.orders.length },
          { value: 'holdings', label: '보유', count: held.length },
          { value: 'trades', label: '끝난 거래', count: run.trades.length },
        ]}
      >
        {tab === 'orders' && (
          <OrderTable
            orders={run.orders} selected={order} onLine={onLine}
            empty={
              buys ? (
                <Empty title="주문이 없어요" text="매수 조건이 한 종목에서 모두 맞으면 주문을 내요." />
              ) : (
                <Empty title="사고팔지 않는 전략이에요" text="차트에 그리거나 알리기만 하는 코드라서 주문을 내지 않아요." />
              )
            }
          />
        )}
        {tab === 'holdings' && <Holdings positions={held} cash={run.account.cash} />}
        {tab === 'trades' && (
          <TradeTable
            trades={run.trades}
            empty={<Empty title="끝난 거래가 없어요" text="산 종목을 모두 팔면 한 건이 돼요." />}
          />
        )}
      </Tabs>
    </Panel>
  );
}

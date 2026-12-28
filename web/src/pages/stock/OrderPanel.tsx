import type { Order, StockDetail } from '../../api/types';
import { awaiting } from '../../parts/orders';
import { Help, Panel, Segmented, Tabs } from '../../ui';
import type { Draft, Edit, Mode } from './order/draft';
import { OrderForm } from './order/OrderForm';
import { WaitingOrders } from './order/WaitingOrders';
import styles from './OrderPanel.module.css';

const MODES: { value: Mode; label: string }[] = [
  { value: 'normal', label: '일반주문' }, { value: 'condition', label: '조건주문' },
];

export interface OrderPanelProps {
  stock: StockDetail;
  draft: Draft;
  onDraft: Edit<Draft>;
  /** 계좌의 모든 주문. 아직 읽지 못했으면 undefined */
  orders: Order[] | undefined;
  /** 주문을 냈거나 고쳤거나 거둔 뒤에 주문 목록을 다시 읽는다 */
  onChanged: () => void;
}

/** 주문 창. 일반주문은 바로 시장에 내고, 조건주문은 가격이 조건에 닿으면 낸다 */
export function OrderPanel({ stock, draft, onDraft, orders, onChanged }: OrderPanelProps) {
  const { mode, action, change } = draft;
  /** 열어 둔 정정 칸은 닫는다. 그 주문은 다른 종류의 목록에 없다 */
  const setMode = (next: Mode) => onDraft({ mode: next, change: null });

  const conditional = mode === 'condition';
  const open = orders?.filter((o) => o.symbol === stock.symbol && o.status === 'open');
  const here = open?.filter((o) => awaiting(o) === conditional);
  const waiting = here?.length ? <span className={styles.count}>{here.length}</span> : null;

  return (
    <Panel flush aria-label="주문" className={styles.panel}>
      <div className={styles.window}>
        <Help plain className={styles.mock} text="연습용 가짜 돈으로 주문해요. 실제 돈은 움직이지 않아요.">모의</Help>
        <Tabs label="주문 종류" className={styles.modes} tabs={MODES} value={mode} onChange={setMode}>
          <Segmented
            label="할 일" wide className={styles.actions} value={action} onChange={(next) => onDraft({ action: next })}
            options={[
              { value: 'buy', label: '매수' }, { value: 'sell', label: '매도' },
              { value: 'change', label: <>정정/취소{waiting}</> },
            ]}
          />
          {action === 'change' ? (
            <WaitingOrders
              key={mode} stock={stock} conditional={conditional} orders={here} all={orders}
              elsewhere={open && here ? open.length - here.length : 0}
              onElsewhere={() => setMode(conditional ? 'normal' : 'condition')} onChanged={onChanged} change={change}
              onChange={(next) => onDraft((was) => ({ change: typeof next === 'function' ? next(was.change) : next }))}
            />
          ) : (
            <OrderForm
              {...{ stock, conditional, onChanged }} side={action} values={draft} onEdit={onDraft} orders={orders ?? []}
            />
          )}
        </Tabs>
      </div>
    </Panel>
  );
}

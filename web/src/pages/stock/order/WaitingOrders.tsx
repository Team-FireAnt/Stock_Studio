import { useLayoutEffect, useRef, useState, type MouseEvent, type RefObject } from 'react';
import { flushSync } from 'react-dom';
import { api } from '../../../api/client';
import type { Order, StockDetail } from '../../../api/types';
import { hms, num, won } from '../../../format';
import { awaiting, conditionOf, SIDE } from '../../../parts/orders';
import marks from '../../../parts/orders.module.css';
import { useMeant } from '../../../parts/useMeant';
import { reloadAccount } from '../../../state/account';
import { toastError } from '../../../state/toast';
import { Button, Empty, Skeleton } from '../../../ui';
import { aimOf, awayText } from '../order';
import { ChangeForm } from './ChangeForm';
import type { Draft, Edit, Values } from './draft';
import styles from './WaitingOrders.module.css';

export interface WaitingOrdersProps {
  stock: StockDetail;
  /** 조건을 기다리는 주문을 보는지, 시장에 나가 있는 주문을 보는지 */
  conditional: boolean;
  /** 이 종목의 기다리는 주문. 아직 읽지 못했으면 undefined */
  orders: Order[] | undefined;
  /** 계좌의 모든 주문. 고치던 주문이 어떻게 끝났는지 찾는다 */
  all: Order[] | undefined;
  /** 다른 탭에 있는 이 종목의 기다리는 주문의 수 */
  elsewhere: number;
  onElsewhere: () => void;
  /** 고치고 있는 주문과 고친 값 */
  change: Draft['change'];
  onChange: (change: Draft['change'] | ((was: Draft['change']) => Draft['change'])) => void;
  onChanged: () => void;
}

/** 이 종목의 기다리는 주문. 여기서 고치고 거둔다 */
export function WaitingOrders(props: WaitingOrdersProps) {
  const { stock, conditional, orders, all, elsewhere, onElsewhere, change, onChange, onChanged } = props;
  const changing = change?.id ?? null;
  const box = useRef<HTMLDivElement>(null);
  // 정정 칸을 열고 닫을 때도 줄이 움직인다
  const meant = useMeant([changing, ...(orders ?? []).map((o) => o.id)].join());
  /** 고치던 주문이 이 목록을 떠났는지 */
  const left = changing !== null && !!orders && !orders.some((o) => o.id === changing);
  useLayoutEffect(() => {
    // 치던 칸이 사라져도 초점이 화면 맨 위로 가지 않게 한다
    if (left && document.activeElement === document.body) box.current?.focus();
  }, [left]);
  if (!orders) return <div className={styles.list}><Skeleton height={76} /></div>;

  const gone = left ? all?.find((o) => o.id === changing) : undefined;
  function read() {
    onChange(null);
    box.current?.focus();
  }
  return (
    <div ref={box} tabIndex={-1} role="group" aria-label="기다리는 주문" className={styles.list}>
      {gone && (
        <div role="alert" className={styles.gone}>
          <p>{endOf(gone)}</p>
          <Button size="s" onClick={read}>확인</Button>
        </div>
      )}
      {orders.length > 0 && (
        <ul>
          {orders.map((order) => (
            <Row
              key={order.id} order={order} stock={stock} box={box} meant={meant} onChanged={onChanged}
              values={order.id === changing ? change : null}
              onOpen={() => onChange({ id: order.id, ...valuesOf(order, stock.price) })} onClose={() => onChange(null)}
              onEdit={(part) => onChange((was) => was && { ...was, ...(typeof part === 'function' ? part(was) : part) })}
            />
          ))}
        </ul>
      )}
      {orders.length === 0 && !gone && (
        <Empty title={conditional ? '걸어 둔 조건이 없어요' : '기다리는 주문이 없어요'} className={styles.empty} />
      )}
      {elsewhere > 0 && (
        <Button size="s" kind="quiet" className={styles.elsewhere} onClick={onElsewhere}>
          {`${conditional ? '일반주문' : '조건주문'} ${num(elsewhere)}건 보기`}
        </Button>
      )}
    </div>
  );
}

/** 고치는 사이에 주문이 목록에서 사라졌을 때 할 말 */
function endOf({ status, note }: Order): string {
  if (status === 'open') return '고치는 사이에 조건이 맞아서 주문이 나갔어요. 일반주문에서 볼 수 있어요.';
  if (status === 'filled') return '고치는 사이에 모두 체결됐어요.';
  return `고치는 사이에 주문이 끝났어요. ${note}`;
}

/** 정정 칸을 열 때의 값. 낸 그대로다 */
const valuesOf = ({ limit_price, quantity, trigger }: Order, now: number | null): Values => ({
  kind: limit_price === null ? 'market' : 'limit', price: limit_price ?? now, quantity,
  trigger: trigger?.price ?? null, when: trigger?.when ?? null,
});

interface RowProps {
  order: Order;
  stock: StockDetail;
  box: RefObject<HTMLDivElement | null>;
  /** 이 줄을 보고 누른 것인지 */
  meant: (e: MouseEvent) => boolean;
  /** 정정 칸을 열었으면 고친 값 */
  values: Values | null;
  onOpen: () => void;
  onClose: () => void;
  onEdit: Edit<Values>;
  onChanged: () => void;
}
function Row({ order, stock, box, meant, values, onOpen, onClose, onEdit, onChanged }: RowProps) {
  const [busy, setBusy] = useState(false);
  const open = useRef<HTMLButtonElement>(null);

  async function cancel(e: MouseEvent) {
    if (!meant(e)) return;
    setBusy(true);
    try {
      await api.del(`/orders/${order.id}`); // 취소됐다는 알림은 서버가 보낸다
      box.current?.focus(); // 줄이 사라져도 초점이 화면 맨 위로 가지 않게 한다
    } catch (err) {
      toastError(err); // 누르는 사이에 체결됐을 수 있다. 목록을 다시 읽으면 결과가 보인다
      setBusy(false);
    }
    onChanged();
    void reloadAccount();
  }
  function close() {
    flushSync(onClose);
    open.current?.focus();
  }

  return (
    <li className={styles.row}>
      <div className={styles.what}>
        <span className={marks.side} data-side={order.side}>{SIDE[order.side]}</span>
        <strong>{num(order.quantity)}주</strong>
        <span>{order.limit_price === null ? '시장가' : won(order.limit_price)}</span>
        <time>{hms(order.t)}</time>
      </div>
      <State order={order} now={stock.price} />
      {values ? (
        <ChangeForm {...{ order, stock, values, onEdit, onChanged }} onClose={close} />
      ) : (
        <div className={styles.buttons}>
          {/* 전략이 낸 주문은 전략이 관리한다. 거두는 것만 된다 */}
          {order.origin === 'manual' && <Button ref={open} size="s" onClick={onOpen}>정정</Button>}
          <Button size="s" busy={busy} onClick={cancel}>취소</Button>
        </div>
      )}
    </li>
  );
}

function State({ order, now }: { order: Order; now: number | null }) {
  const { trigger, filled, quantity, origin } = order;
  const aim = trigger && now ? aimOf(trigger.price, now) : null;
  const fills = filled ? `${num(quantity)}주 가운데 ${num(filled)}주 체결됐어요` : '체결을 기다려요';
  return (
    <p className={styles.state}>
      {trigger && `${conditionOf(trigger)} 주문`}
      {trigger && awaiting(order) && aim?.when === trigger.when && ` · ${awayText(aim.away)} 남았어요`}
      {trigger?.t != null && ` · ${hms(trigger.t)}에 나갔어요`}
      {!awaiting(order) && <span>{origin === 'manual' ? fills : `전략이 낸 주문 · ${fills}`}</span>}
    </p>
  );
}

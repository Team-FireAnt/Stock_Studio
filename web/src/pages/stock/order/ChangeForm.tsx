import { useState, type SyntheticEvent } from 'react';
import { api } from '../../../api/client';
import type { Order, OrderChange, StockDetail } from '../../../api/types';
import { num } from '../../../format';
import { awaiting } from '../../../parts/orders';
import { noRepeat, useFixed } from '../../../parts/useMeant';
import { reloadAccount } from '../../../state/account';
import { toast } from '../../../state/toast';
import { Button } from '../../../ui';
import { aimAt, fitPrice, triggerOf, UNPRICED } from '../order';
import styles from './ChangeForm.module.css';
import type { Edit, Values } from './draft';
import { ConditionLine, Line, PriceLine, QuantityField, Quiet } from './fields';
import { FIXED, Note } from './Note';
import { useAnswer } from './useAnswer';

export interface ChangeFormProps {
  order: Order;
  stock: StockDetail;
  /** 고친 값 */
  values: Values;
  onEdit: Edit<Values>;
  onClose: () => void;
  onChanged: () => void;
}

/** 정정. 고친 값으로 주문을 통째로 바꾼다. 서버가 막으면 까닭을 보여 주고 원래 주문은 그대로다 */
export function ChangeForm({ order, stock, values, onEdit, onClose, onChanged }: ChangeFormProps) {
  const { kind, price, quantity, trigger } = values;
  const [busy, setBusy] = useState(false);
  const now = stock.price ?? 0; // 조건은 오늘 첫 거래가 나온 뒤에만 걸 수 있어서, 고칠 조건이 있으면 이것도 오늘의 가격이다
  const limits = { upper: stock.upper_limit, lower: stock.lower_limit };
  const waiting = awaiting(order);
  const about = (at = { price, trigger }) => [kind, at.price, at.trigger, quantity].join();
  const answer = useAnswer(about());
  const { fixed: noteFix, unseen } = useFixed();

  async function save(e: SyntheticEvent) {
    e.preventDefault();
    if (busy || unseen(e)) return;
    const limit = kind === 'limit' ? price : null;
    const at = waiting ? trigger : null;
    if (waiting && !at) return answer.say('조건 가격을 적어 주세요');
    if (kind === 'limit' && !limit) return answer.say('가격을 적어 주세요');
    if (!quantity) return answer.say('수량을 적어 주세요');
    const fixed = { price: limit ? fitPrice(limit, limits) : price, trigger: at ? fitPrice(at, limits) : trigger };
    if (fixed.price !== price || fixed.trigger !== trigger) {
      onEdit({ price: fixed.price, ...aimAt(fixed.trigger, now, values) });
      noteFix();
      return answer.say(FIXED, about(fixed));
    }
    const next: OrderChange = { quantity, limit_price: limit };
    if (at) {
      const to = triggerOf(at, values.when, now);
      if (!to) return answer.say(UNPRICED);
      next.trigger = to;
    }
    const asked = about();
    setBusy(true);
    answer.clear();
    try {
      await api.put<Order>(`/orders/${order.id}`, next);
      toast({ level: 'good', text: `${order.name} 주문을 고쳤어요` });
      if (answer.still(asked)) onClose(); // 기다리는 사이에 또 고쳤으면 이어서 고치게 둔다
    } catch (err) {
      answer.refuse(asked, err instanceof Error ? err.message : String(err), `${order.name} 주문 정정`);
    }
    setBusy(false);
    onChanged();
    void reloadAccount();
  }

  return (
    <form className={styles.form} aria-label="주문 정정" onSubmit={save} onKeyDown={noRepeat}>
      {waiting && (
        <ConditionLine
          value={trigger} when={values.when} onChange={(next) => onEdit(aimAt(next, now, values))}
          now={now} traded={now} limits={limits} autoFocus
        />
      )}
      <PriceLine
        {...{ kind, now, limits }} side={order.side} trigger={waiting ? trigger : null} autoFocus={!waiting}
        value={price} onChange={(next) => onEdit({ price: next })} onKind={(next) => onEdit({ kind: next })}
      />
      <Line label="수량">
        <QuantityField value={quantity} onChange={(next) => onEdit({ quantity: next })} min={order.filled + 1} />
        {order.filled > 0 && <Quiet>{`이미 체결된 ${num(order.filled)}주를 넣은 전체 수량이에요`}</Quiet>}
      </Line>
      {answer.text && <Note text={answer.text} tone="answer" />}
      <div className={styles.buttons}>
        <Button size="s" onClick={onClose}>닫기</Button>
        <Button type="submit" size="s" kind="primary" busy={busy}>저장</Button>
      </div>
    </form>
  );
}

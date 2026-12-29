import { useRef, useState, type SyntheticEvent } from 'react';
import { api, useApi } from '../../../api/client';
import { useChannel } from '../../../api/live';
import type { Constitution, Order, OrderRequest, Side, StockDetail } from '../../../api/types';
import { num, won } from '../../../format';
import { conditionOf, SIDE } from '../../../parts/orders';
import marks from '../../../parts/orders.module.css';
import { noRepeat, useFixed } from '../../../parts/useMeant';
import { reloadAccount, useAccount } from '../../../state/account';
import { useStatus } from '../../../state/status';
import { toast } from '../../../state/toast';
import { Button } from '../../../ui';
import { Limits } from '../Limits';
import {
  aimAt, closedWhy, fitPrice, holdingOf, isReached, NO_ROOM, roomsToBuy, sharesFor, tightest, tradedToday, triggerOf,
  UNPRICED, worstPrice,
} from '../order';
import type { Edit, Values } from './draft';
import { ConditionLine, Facts, PriceLine, QuantityLine, Quiet, TotalLine } from './fields';
import { FIXED, Note, type NoteProps } from './Note';
import styles from './OrderForm.module.css';
import { useAnswer } from './useAnswer';

export interface OrderFormProps {
  stock: StockDetail;
  side: Side;
  /** 조건주문인지 */
  conditional: boolean;
  values: Values;
  onEdit: Edit<Values>;
  orders: readonly Order[];
  onChanged: () => void;
}

/** 매수와 매도. 화면은 미리 알려 주기만 하고, 받을지 막을지는 서버가 정한다 */
export function OrderForm({ stock, side, conditional, values, onEdit, orders, onChanged }: OrderFormProps) {
  const { kind, price, quantity, trigger } = values;
  const [busy, setBusy] = useState(false);
  const sending = useRef(false); // 화면이 다시 그려지기 전에 또 눌러도 주문은 한 번만 나간다
  const account = useAccount().data;
  const law = useApi<Constitution>('/constitution');
  useChannel('alerts', law.reload); // 하루 손실 한도에 닿으면 새로 살 수 없게 된다
  const status = useStatus();

  const buying = side === 'buy';
  const now = stock.price ?? 0;
  const traded = tradedToday(stock, status?.now);
  const limits = { upper: stock.upper_limit, lower: stock.lower_limit };
  /** 시장가의 기준. 조건주문은 조건 가격에 닿았을 때 나간다 */
  const base = conditional ? (trigger ?? 0) : now;
  /** 금액을 셈하는 가격과, 한도를 따지는 가격 */
  const each = kind === 'market' ? base : (price ?? 0);
  const worst = kind === 'market' && base ? worstPrice(side, base, limits) : each;

  const held = account && holdingOf(account, orders, stock.symbol);
  const rooms = account && law.data ? roomsToBuy(account, law.data, orders, stock) : [];
  const tight = buying && worst > 0 ? tightest(rooms, worst) : null;
  const most = buying ? tight?.shares : held?.free;
  const over = quantity !== null && worst > 0 ? rooms.find((room) => sharesFor(room, worst) < quantity) : undefined;
  /** 거래 헌법이 남겨 둔 금액들. 현금은 따로 적는다 */
  const allowed = rooms.filter((r) => r.id !== 'cash').map((r) => r.left);

  /** 지금은 주문을 받지 않는 까닭. 손실 한도에 닿았을 때는 사는 것만 막힌다 */
  const closed = (status && closedWhy(status.phase)) ?? (buying && law.data?.halted ? law.data.halted_note : null);
  const early = !traded; // 첫 거래를 받으면 아직 거래가 없다는 답을 거둔다
  const about = (at = { price, trigger }) => [side, conditional, kind, at.price, at.trigger, quantity, early].join();
  const answer = useAnswer(about());
  const { fixed: noteFix, unseen } = useFixed();
  /** 버튼 위에 적을 말. 가장 먼저 걸리는 것 하나만 적는다 */
  function note(): NoteProps | null {
    if (closed) return { text: closed, tone: 'calm', icon: 'clock' };
    if (answer.text) return { text: answer.text, tone: 'answer' };
    if (most === undefined) return null;
    if (most > 0) {
      if (quantity === null || quantity <= most) return null;
      return { text: `최대 ${num(most)}주까지 ${buying ? '살' : '팔'} 수 있어요`, tone: 'warn' };
    }
    if (tight) return { text: NO_ROOM[tight.room.id], tone: 'calm' };
    return { text: held?.quantity ? '가진 주식을 모두 내놓았어요' : '팔 주식이 없어요', tone: 'calm' };
  }

  /** 빈 칸이 있으면 거기로 가고, 호가 단위에 맞지 않는 가격은 고치기만 한다. 고친 가격을 보고 다시 누르게 한다 */
  function ready(form: HTMLFormElement): boolean {
    const missing = [
      { name: 'trigger', empty: conditional && !trigger, text: '조건 가격을 적어 주세요' },
      { name: 'price', empty: kind === 'limit' && !price, text: '가격을 적어 주세요' },
      { name: 'quantity', empty: !quantity, text: '수량을 적어 주세요' },
    ].find((field) => field.empty);
    if (missing) {
      form.querySelector<HTMLInputElement>(`input[name=${missing.name}]`)?.focus();
      answer.say(missing.text);
      return false;
    }
    const fixed = {
      price: kind === 'limit' && price ? fitPrice(price, limits) : price,
      trigger: conditional && trigger ? fitPrice(trigger, limits) : trigger,
    };
    if (fixed.price === price && fixed.trigger === trigger) return true;
    onEdit({ price: fixed.price, ...aimAt(fixed.trigger, traded, values) });
    answer.say(FIXED, about(fixed));
    noteFix();
    return false;
  }

  async function send(e: SyntheticEvent<HTMLFormElement>) {
    e.preventDefault();
    if (sending.current || unseen(e) || !ready(e.currentTarget) || !quantity) return;
    const order: OrderRequest = { symbol: stock.symbol, side, quantity, limit_price: kind === 'market' ? null : price };
    if (conditional && trigger) {
      const to = triggerOf(trigger, values.when, traded);
      if (!to) return answer.say(UNPRICED);
      order.trigger = to;
    }
    let done = '주문을 냈어요';
    if (order.trigger) {
      const next = isReached(order.trigger, traded) ? '이미 닿은 가격이라 바로 나가요' : `${conditionOf(order.trigger)} 주문해요`;
      done = `조건을 걸었어요. ${next}`;
    }
    const asked = about();
    const what = `${stock.name} ${num(quantity)}주 ${SIDE[side]}`;
    sending.current = true;
    setBusy(true);
    answer.clear();
    try {
      const { status, note } = await api.post<Order>('/orders', order);
      if (status === 'rejected') answer.refuse(asked, note, `${what} 주문`);
      else {
        toast({ level: 'good', text: `${what} ${done}` });
        // 한 번 더 눌러 같은 주문이 또 나가지 않게 비운다. 기다리는 사이에 새로 친 수량은 다음 주문의 것이다
        onEdit((was) => (was.quantity === quantity ? { quantity: null } : {}));
      }
      onChanged();
      void reloadAccount();
    } catch (err) {
      answer.refuse(asked, err instanceof Error ? err.message : String(err), `${what} 주문`);
    } finally {
      sending.current = false;
      setBusy(false);
    }
  }

  const setQuantity = (next: number | null) => onEdit({ quantity: next });
  const said = note();
  const count = quantity ? `${num(quantity)}주 ` : '';
  return (
    <form className={styles.form} onSubmit={send} onKeyDown={noRepeat}>
      <div className={styles.fields}>
        {conditional && (
          <ConditionLine
            value={trigger} when={values.when} now={now} traded={traded} limits={limits}
            onChange={(next) => onEdit(aimAt(next, traded, values))}
          >
            {!closed && <Quiet>{`오늘 15:20까지 지켜봐요. 그동안 ${buying ? '돈' : '주식'}을 묶어 두지 않아요.`}</Quiet>}
          </ConditionLine>
        )}
        <PriceLine
          {...{ side, kind, now, limits }} trigger={conditional ? trigger : null}
          value={price} onChange={(next) => onEdit({ price: next })} onKind={(next) => onEdit({ kind: next })}
        />
        <QuantityLine value={quantity} onChange={setQuantity} most={most} />
        <TotalLine price={each} quantity={quantity} onQuantity={setQuantity} rough={kind === 'market'}>
          {buying
            ? `주문 가능 금액 ${won(rooms.find((r) => r.id === 'cash')?.left)}`
            : `팔 수 있는 주식 ${held ? num(held.free) : '–'}주`}
        </TotalLine>
        <Facts className={styles.facts}>
          {buying ? (
            <>
              <dt><Limits rooms={rooms} /></dt>
              <dd data-over={(over && over.id !== 'cash') || undefined}>
                {allowed.length > 0 && `${won(Math.min(...allowed))}까지`}
              </dd>
            </>
          ) : (
            <>
              <dt>평균 산 가격</dt>
              <dd>{won(held?.average == null ? null : Math.round(held.average))}</dd>
            </>
          )}
        </Facts>
      </div>
      <div className={styles.foot}>
        {said && <Note {...said} />}
        <Button
          type="submit" size="l" wide busy={busy} disabled={!!closed || most === 0} className={marks.send}
          data-side={side}
        >
          {conditional ? `${count}${SIDE[side]} 조건 걸기` : `${count}${SIDE[side]}하기`}
        </Button>
      </div>
    </form>
  );
}

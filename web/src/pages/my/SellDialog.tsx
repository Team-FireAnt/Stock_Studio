import { useState, type SyntheticEvent } from 'react';
import { api } from '../../api/client';
import type { Account, Order } from '../../api/types';
import { tickSize, toTick } from '../../chart/scale';
import { num, signedWon, won } from '../../format';
import marks from '../../parts/orders.module.css';
import { noRepeat, useFixed } from '../../parts/useMeant';
import { reloadAccount } from '../../state/account';
import { useStatus } from '../../state/status';
import { useStock } from '../../state/stock';
import { toast } from '../../state/toast';
import { Button, Dialog, dirClass, NumberField, Price, Segmented, StockMark } from '../../ui';
import { closedWhy, fitPrice, holdingOf, type PriceKind } from '../stock/order';
import { FIXED, Note, type NoteProps } from '../stock/order/Note';
import { useAnswer } from '../stock/order/useAnswer';
import { estimateSale } from './holdings';
import styles from './SellDialog.module.css';
import { useOrders } from './useOrders';

export interface SellDialogProps {
  account: Account;
  /** 팔 종목. null 이면 닫혀 있다 */
  symbol: string | null;
  onClose: () => void;
}

/** 갖고 있는 주식을 파는 창 */
export function SellDialog({ account, symbol, onClose }: SellDialogProps) {
  // 창을 연 사이에 모두 팔려도 계산이 무너지지 않게, 갖고 있을 때만 양식을 그린다
  const held = account.positions.some((p) => p.symbol === symbol);
  return (
    <Dialog open={symbol !== null} onClose={onClose} title="매도" size="s">
      {symbol !== null && held && <Form account={account} symbol={symbol} onClose={onClose} />}
      {!held && <p>이 종목을 모두 팔았어요.</p>}
    </Dialog>
  );
}

const KINDS = [{ value: 'market', label: '시장가' }, { value: 'limit', label: '지정가' }] as const;
const PARTS = [[0.25, '25%'], [0.5, '50%'], [1, '전부']] as const;

function Form({ account, symbol, onClose }: SellDialogProps & { symbol: string }) {
  const mine = account.positions.filter((p) => p.symbol === symbol);
  const { name, price: now } = mine[0]!;
  const stock = useStock(symbol).data;
  const status = useStatus();
  const closed = status ? closedWhy(status.phase) : null;
  const { quantity: held, free } = holdingOf(account, useOrders().data ?? [], symbol);

  const [kind, setKind] = useState<PriceKind>('market');
  const [asked, setAsked] = useState<number | null>(toTick(now));
  const [wanted, setWanted] = useState<number | null | undefined>(undefined); // 고치기 전에는 팔 수 있는 전부다
  const [busy, setBusy] = useState(false);
  const quantity = wanted === undefined ? free : wanted;
  const price = kind === 'market' ? now : (asked ?? 0);
  /** 가진 것보다 많이 적었다. 없는 주식은 산 값이 없어서 손익을 셈하지 않는다 */
  const over = quantity !== null && quantity > free;
  const sale = over ? null : estimateSale(account.positions, symbol, quantity ?? 0, price);

  const limits = { upper: stock?.upper_limit ?? null, lower: stock?.lower_limit ?? null };
  const about = (at = asked) => [kind, kind === 'limit' && at, quantity].join();
  const answer = useAnswer(about());
  const { fixed, unseen } = useFixed();
  /** 버튼 위에 적을 말. 가장 먼저 걸리는 것 하나만 적는다 */
  function note(): NoteProps | null {
    if (closed) return { text: closed, tone: 'calm', icon: 'clock' };
    if (free === 0) return { text: '모두 팔려고 내놓았어요. 주문이 끝나면 다시 팔 수 있어요.', tone: 'calm', icon: 'clock' };
    if (answer.text) return { text: answer.text, tone: 'answer' };
    return over ? { text: `최대 ${num(free)}주까지 팔 수 있어요`, tone: 'warn' } : null;
  }

  async function send(e: SyntheticEvent) {
    e.preventDefault();
    if (busy || unseen(e)) return;
    const limit_price = kind === 'market' ? null : asked;
    if (limit_price !== null && fitPrice(limit_price, limits) !== limit_price) {
      setAsked(fitPrice(limit_price, limits));
      answer.say(FIXED, about(fitPrice(limit_price, limits)));
      fixed();
      return;
    }
    const sent = about();
    const what = `${name} ${num(quantity)}주 매도 주문`;
    setBusy(true);
    answer.clear();
    try {
      const { status: state, note } = await api.post<Order>('/orders', { symbol, side: 'sell', quantity, limit_price });
      if (state === 'rejected') answer.refuse(sent, note, what);
      else {
        toast({ level: 'good', text: `${what}을 냈어요` });
        void reloadAccount();
        onClose();
      }
    } catch (err) {
      answer.refuse(sent, err instanceof Error ? err.message : String(err), what);
    }
    setBusy(false);
  }
  const said = note();

  return (
    <form className={styles.form} onSubmit={send} onKeyDown={noRepeat}>
      <div className={styles.stock}>
        <StockMark stock={{ symbol, name }} size={36} />
        <div>
          <strong>{name}</strong>
          <p>{free < held ? `${num(held)}주 가운데 ${num(held - free)}주는 팔려고 내놓았어요` : `${num(held)}주를 갖고 있어요`}</p>
        </div>
        <Price value={now} by={stock?.change_pct} unit flash className={styles.now} />
      </div>

      <Segmented label="파는 방법" wide value={kind} onChange={setKind} options={KINDS} />
      {kind === 'market' ? (
        <p className={styles.how}>지금 가격에서 1% 안쪽으로 바로 팔아요.</p>
      ) : (
        <NumberField
          label="가격" unit="원" value={asked} onChange={setAsked} step={tickSize}
          min={limits.lower ?? 1} max={limits.upper ?? undefined} asTyped
          hint="이 가격 이상으로만 팔아요. 15:20까지 기다려요."
        />
      )}
      <div>
        <NumberField label="수량" unit="주" value={quantity} onChange={setWanted} step={1} min={1} max={free || 1} asTyped />
        <div className={styles.parts}>
          {PARTS.map(([part, label]) => (
            <Button key={part} size="s" disabled={!free} onClick={() => setWanted(Math.max(1, Math.floor(free * part)))}>
              {label}
            </Button>
          ))}
        </div>
      </div>

      <dl className={styles.sums}>
        <dt>수수료와 세금</dt>
        <dd>{won(sale?.costs)}</dd>
        <dt>예상 손익</dt>
        <dd className={dirClass(sale?.gain)}>{signedWon(sale?.gain)}</dd>
        <dt className={styles.total}>받을 돈</dt>
        <dd className={styles.total}>{sale ? `약 ${won(sale.received)}` : won(null)}</dd>
      </dl>
      {mine.length > 1 && <p className={styles.note}>직접 산 것부터, 그다음 먼저 산 것부터 팔아요.</p>}

      {said && <Note {...said} />}
      <Button
        type="submit" size="l" wide busy={busy} disabled={!!closed || !free || !quantity || !price}
        className={marks.send} data-side="sell"
      >
        {num(quantity)}주 매도하기
      </Button>
    </form>
  );
}

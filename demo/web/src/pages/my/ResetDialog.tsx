import { Link } from 'react-router';
import { api } from '../../api/client';
import type { Account } from '../../api/types';
import { num, won } from '../../format';
import { setAccount } from '../../state/account';
import { toast } from '../../state/toast';
import { Button, Dialog, Icon } from '../../ui';
import styles from './ResetDialog.module.css';
import { useAction } from './useAction';
import { useOrders } from './useOrders';

export interface ResetDialogProps {
  account: Account;
  open: boolean;
  onClose: () => void;
}

/** 모의 계좌를 처음으로 되돌리기 전에 무엇이 사라지고 무엇이 남는지 알리고 묻는다 */
export function ResetDialog({ account, open, onClose }: ResetDialogProps) {
  return (
    <Dialog open={open} onClose={onClose} title="계좌를 처음으로 되돌릴까요?" size="s">
      <Body account={account} onClose={onClose} />
    </Dialog>
  );
}

function Body({ account, onClose }: Omit<ResetDialogProps, 'open'>) {
  const { busy, error, run } = useAction();
  const orders = useOrders();
  const stocks = new Set(account.positions.map((p) => p.symbol)).size;
  const waiting = orders.data?.filter((o) => o.status === 'open').length ?? 0;

  async function reset() {
    if (!(await run(async () => setAccount(await api.post<Account>('/account/reset'))))) return;
    orders.set([]);
    toast('모의 계좌를 처음으로 되돌렸어요');
    onClose();
  }
  return (
    <div className={styles.body}>
      <ul>
        <li>현금이 {won(account.initial)}으로 돌아가요.</li>
        {stocks > 0 && <li>보유 종목 {num(stocks)}개가 사라져요.</li>}
        {waiting > 0 && <li>기다리는 주문 {num(waiting)}건을 취소해요.</li>}
        <li>지금까지의 주문과 손익을 다시 볼 수 없어요.</li>
      </ul>
      <p>
        전략과 알림은 그대로 있어요. 거래 헌법의 하루 한도도 이어져요.{' '}
        {account.day_buy > 0 && `오늘 산 ${won(account.day_buy)}은 되돌린 뒤에도 세고, `}
        손실 한도에 닿았다면 다음 거래일까지 새로 사지 않아요.
      </p>
      {error && (
        <div role="alert" className={styles.refused}>
          <Icon name="warning" size={18} />
          <p>
            {error} <Link to="/strategies">전략 화면으로 가기</Link>
          </p>
        </div>
      )}
      <div className={styles.actions}>
        <Button onClick={onClose}>취소</Button>
        <Button kind="danger" busy={busy} onClick={reset}>처음으로 되돌리기</Button>
      </div>
    </div>
  );
}

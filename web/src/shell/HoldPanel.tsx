import type { Account } from '../api/types';
import { num, won } from '../format';
import { useCashToOrder } from '../pages/stock/useOrders';
import { reloadAccount, useAccount } from '../state/account';
import { ButtonLink, Change, Empty, Loaded, Price, Skeleton } from '../ui';
import { DockBones, DockPanel, DockRow, type DockPanelProps } from './DockParts';
import styles from './HoldPanel.module.css';

/** 모의투자 계좌의 평가 금액과 보유 종목 */
export function HoldPanel({ close }: DockPanelProps) {
  const account = useAccount();
  return (
    <DockPanel title="보유 종목" close={close}>
      <Loaded from={{ ...account, reload: reloadAccount }} skeleton={<Bones />}>
        {(a) => (
          <>
            <Summary account={a} />
            {a.positions.length === 0 ? (
              <Empty icon="wallet" title="보유한 종목이 없어요" text="종목 화면에서 사거나, 전략을 켜면 여기에 나와요." />
            ) : (
              <ul>
                {a.positions.map((p) => (
                  <DockRow
                    key={`${p.symbol}-${p.run_id}`} stock={p} sub={`${num(p.quantity)}주`}
                    amount={p.value} pct={p.pnl_pct}
                  />
                ))}
              </ul>
            )}
          </>
        )}
      </Loaded>
    </DockPanel>
  );
}

const Summary = ({ account: a }: { account: Account }) => {
  const cash = useCashToOrder();
  return (
    <section aria-label="모의투자 계좌" className={styles.summary}>
      <p className={styles.label}>모의투자 총 평가 금액</p>
      <p className={styles.total}>
        <Price value={a.equity} unit />
      </p>
      <dl>
        <dt>오늘 손익</dt>
        <dd>
          <Change pct={a.day_pnl_pct} amount={a.day_pnl} />
        </dd>
        <dt>주문 가능 금액</dt>
        <dd>{won(cash)}</dd>
      </dl>
      <ButtonLink to="/my" size="s" wide>
        자세히 보기
      </ButtonLink>
    </section>
  );
};

const Bones = () => (
  <>
    <Skeleton height={166} className={styles.bone} />
    <DockBones rows={4} />
  </>
);

import type { CSSProperties } from 'react';
import { useApi } from '../../api/client';
import type { Account, Constitution } from '../../api/types';
import { share, won } from '../../format';
import { Panel, StockLink } from '../../ui';
import { sharesOf } from './holdings';
import styles from './Shares.module.css';

/** 현금과 종목이 계좌에서 차지하는 비중. 거래 헌법이 정한 한 종목의 최대 비중을 점선으로 함께 긋는다 */
export function Shares({ account }: { account: Account }) {
  const limit = useApi<Constitution>('/constitution').data?.rules.find((r) => r.id === 'max_weight_pct')?.value;
  const cash = account.equity > 0 ? (account.cash / account.equity) * 100 : 0;
  return (
    <Panel title="계좌 비중">
      <ul className={styles.list} style={{ '--limit': limit === undefined ? undefined : `${limit}%` } as CSSProperties}>
        {sharesOf(account).map((s) => (
          <li key={s.symbol}>
            <StockLink stock={s} mark={0} />
            <Bar pct={s.pct} value={s.value} limited={limit !== undefined} />
          </li>
        ))}
        <li>
          <span className={styles.cash}>현금</span>
          <Bar pct={cash} value={account.cash} />
        </li>
      </ul>
      {limit !== undefined && (
        <p className={styles.note}>
          <i aria-hidden />
          점선은 거래 헌법이 정한 한 종목의 최대 비중 {share(limit, limit % 1 ? 1 : 0)}예요.
        </p>
      )}
    </Panel>
  );
}

function Bar({ pct, value, limited }: { pct: number; value: number; limited?: boolean }) {
  return (
    <>
      <span className={styles.amount}>
        <b>{share(pct)}</b> {won(value)}
      </span>
      <span aria-hidden className={styles.track} data-limited={limited || undefined}>
        <i style={{ width: `${Math.min(pct, 100)}%` }} />
      </span>
    </>
  );
}

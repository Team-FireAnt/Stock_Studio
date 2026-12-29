import { useApi } from '../../api/client';
import type { Account, Constitution } from '../../api/types';
import { won } from '../../format';
import { ButtonLink, Meter } from '../../ui';
import { toneOf } from '../my/rules';
import styles from './LimitBar.module.css';

/** 오늘 거래 헌법의 한도를 얼마나 썼는지. 계좌를 따라 바로 바뀐다 */
export function LimitBar({ account }: { account: Account }) {
  const rules = useApi<Constitution>('/constitution').data?.rules;
  const used = { daily_buy_limit: account.day_buy, daily_loss_limit: Math.max(0, -account.day_pnl) };
  return (
    <div className={styles.row}>
      {(['daily_buy_limit', 'daily_loss_limit'] as const).map((id) => {
        const rule = rules?.find((r) => r.id === id);
        return (
          <Meter
            key={id} className={styles.meter} label={rule?.label ?? ''} value={used[id]} max={rule?.value ?? 0}
            text={rule && `${won(used[id])} / ${won(rule.value)}`} tone={rule && toneOf(used[id], rule.value)}
          />
        );
      })}
      <ButtonLink to="/my/constitution" kind="quiet" size="s">거래 헌법 보기</ButtonLink>
    </div>
  );
}

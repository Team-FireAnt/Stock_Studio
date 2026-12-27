import { Link } from 'react-router';
import { useApi } from '../../api/client';
import { useChannel } from '../../api/live';
import type { Constitution } from '../../api/types';
import { hm, kst, num } from '../../format';
import { newestFirst } from '../../parts/orders';
import { useStatus } from '../../state/status';
import { Icon, Loaded, Panel, Skeleton, StockLink } from '../../ui';
import styles from './ConstitutionTab.module.css';
import { pickOrders } from './orderFilter';
import { RuleRow } from './RuleRow';
import { useOrders } from './useOrders';

/** 오늘 쓴 양을 다시 읽는 간격(ms). 갖고 있는 종목의 가격을 따라 손실과 비중이 바뀐다 */
const EVERY = 3_000;

/** 내가 정한 다섯 한도와 오늘 쓴 양. 한도는 여기서만 바꿀 수 있다 */
export function ConstitutionTab() {
  const law = useApi<Constitution>('/constitution', { every: EVERY });
  useChannel('alerts', law.reload); // 손실 한도에 닿으면 알림이 온다
  const saved = (next: Constitution) => {
    law.set(next);
    law.reload(); // 저장하기 전에 보낸 읽기의 답이 늦게 와서 덮지 않게 한다
  };
  return (
    <div className={styles.columns}>
      <Panel title="내가 정한 한도" sub="엄격하게 바꾸면 바로, 느슨하게 바꾸면 다음 거래일부터" flush>
        <Loaded from={law} skeleton={<Bones />}>
          {({ rules, pending_from, halted, halted_note }) => (
            <>
              {halted && (
                <div role="status" className={styles.halted}>
                  <Icon name="lock" />
                  <p>
                    <strong>{halted_note}</strong>
                    갖고 있는 주식은 지금도 팔 수 있어요.
                  </p>
                </div>
              )}
              <ul className={styles.rules}>
                {rules.map((rule) => <RuleRow key={rule.id} rule={rule} from={pending_from} onSaved={saved} />)}
              </ul>
            </>
          )}
        </Loaded>
      </Panel>
      <div className={styles.side}>
        <Panel title="한도를 바꾸면">
          <dl className={styles.how}>
            <dt>더 엄격하게 바꿀 때</dt>
            <dd>저장하면 바로 적용돼요.</dd>
            <dt>더 느슨하게 바꿀 때</dt>
            <dd>다음 거래일부터 적용돼요. 손실을 본 날 급하게 한도를 푸는 일을 막아요.</dd>
            <dt>전략과 AI</dt>
            <dd>이 한도를 바꿀 수 없어요. 전략에는 여기와 같거나 더 엄격한 한도만 적을 수 있어요.</dd>
          </dl>
        </Panel>
        <Blocked />
      </div>
    </div>
  );
}

/** 옆에 적는 막힌 주문의 수 */
const SHOWN = 4;

/** 오늘 막힌 주문과 까닭 */
function Blocked() {
  const orders = useOrders();
  const now = useStatus()?.now;
  const today = now === undefined ? '' : kst(now).day;
  return (
    <Panel title="오늘 막힌 주문">
      <Loaded from={orders} skeleton={<Skeleton height={48} />}>
        {(all) => {
          const blocked = newestFirst(pickOrders(all, { show: 'stopped', day: today })).filter((o) => o.status === 'rejected');
          if (blocked.length === 0) return <p className={styles.none}>오늘은 막힌 주문이 없어요.</p>;
          return (
            <>
              <ul className={styles.blocked}>
                {blocked.slice(0, SHOWN).map((o) => (
                  <li key={o.id}>
                    <StockLink stock={o} mark={0} />
                    <span>{hm(o.t)} · {o.side === 'buy' ? '매수' : '매도'} {num(o.quantity)}주</span>
                    <p>{o.note}</p>
                  </li>
                ))}
              </ul>
              <Link to={`/my/orders?show=stopped&day=${today}`} className={styles.more}>
                {blocked.length > SHOWN ? `${num(blocked.length)}건 모두 보기` : '주문 내역에서 보기'}
                <Icon name="chevron-right" size={16} />
              </Link>
            </>
          );
        }}
      </Loaded>
    </Panel>
  );
}

const Bones = () => (
  <ul className={styles.rules}>
    {[0, 1, 2, 3, 4].map((i) => (
      <li key={i} className={styles.bone}>
        <Skeleton width={120} height={14} />
        <Skeleton width={160} height={22} />
        <Skeleton width={260} height={14} />
      </li>
    ))}
  </ul>
);

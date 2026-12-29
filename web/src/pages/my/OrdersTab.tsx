import { useSearchParams } from 'react-router';
import { api } from '../../api/client';
import type { Order } from '../../api/types';
import { kst, longDay, num } from '../../format';
import { OrderTable } from '../../parts/OrderTable';
import { useStatus } from '../../state/status';
import { toastError } from '../../state/toast';
import { Button, Empty, Loaded, Panel, Segmented, Select, SkeletonRows, Table } from '../../ui';
import { countOrders, daysOf, pickOrders, showOf, SHOWS, type OrderFilter, type Show } from './orderFilter';
import styles from './OrdersTab.module.css';
import { MOST, useOrders } from './useOrders';

const LABEL: Record<Show, string> = { all: '전체', open: '기다리는 중', filled: '체결', stopped: '막힘·취소' };

/** 모의 계좌의 주문. 직접 낸 것과 전략이 낸 것을 함께 본다 */
export function OrdersTab() {
  const orders = useOrders();
  const [params, setParams] = useSearchParams();
  const filter = { show: showOf(params.get('show')), day: params.get('day') ?? '' };
  const change = (next: Partial<OrderFilter>) => {
    const { show, day } = { ...filter, ...next };
    setParams({ ...(show !== 'all' && { show }), ...(day && { day }) }, { replace: true });
  };

  async function cancel({ id }: Order) {
    try {
      await api.del(`/orders/${id}`); // 취소됐다는 알림은 서버가 보낸다
    } catch (e) {
      toastError(e);
    }
    orders.reload();
  }
  return (
    <Loaded from={orders} skeleton={<Bones />}>
      {(all) => (
        <Panel
          title="주문 내역" sub={all.length >= MOST && `최근 ${num(MOST)}건까지 보여요`} flush
          actions={<Filters orders={all} filter={filter} onChange={change} />}
        >
          <OrderTable
            orders={pickOrders(all, filter)} onCancel={cancel}
            empty={<None some={all.length > 0} onAll={() => change({ show: 'all', day: '' })} />}
          />
        </Panel>
      )}
    </Loaded>
  );
}

interface FiltersProps {
  orders: readonly Order[];
  filter: OrderFilter;
  onChange: (next: Partial<OrderFilter>) => void;
}
function Filters({ orders, filter: { show, day }, onChange }: FiltersProps) {
  const today = kst(useStatus()?.now ?? 0).day;
  const count = countOrders(orders, day);
  // 주소에 적힌 날에 주문이 없어도 고른 날이 무엇인지는 보여 준다
  const days = [...new Set([...daysOf(orders), ...(day ? [day] : [])])].sort().reverse();
  return (
    <div className={styles.filters}>
      <Select
        label="날짜" hideLabel size="s" value={day} onChange={(next) => onChange({ day: next })}
        options={[
          { value: '', label: '모든 날' },
          ...days.map((d) => ({ value: d, label: d === today ? `오늘 ${longDay(d)}` : longDay(d) })),
        ]}
      />
      <Segmented
        label="주문 상태" size="s" value={show} onChange={(next) => onChange({ show: next })}
        options={SHOWS.map((s) => ({
          value: s, label: <>{LABEL[s]} <span className={styles.count}>{num(count[s])}</span></>,
        }))}
      />
    </div>
  );
}

function None({ some, onAll }: { some: boolean; onAll: () => void }) {
  if (some) return <Empty title="여기에 맞는 주문이 없어요" action={<Button onClick={onAll}>모든 주문 보기</Button>} />;
  return (
    <Empty title="아직 주문이 없어요" text="종목 화면에서 사고팔거나 전략을 켜면, 막힌 주문까지 모두 여기에 남아요." />
  );
}

const Bones = () => (
  <Panel title="주문 내역" flush>
    <Table label="주문을 읽고 있어요">
      <tbody>
        <SkeletonRows rows={8} cols={7} />
      </tbody>
    </Table>
  </Panel>
);

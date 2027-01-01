import { useState } from "react";
import { useSearchParams } from "react-router";
import { Link } from "@/components/link";
import { DayPicker, useMarketDays } from "@/components/Calendar";
import { Icon } from "@/components/Icon";
import { StockName } from "@/components/stock";
import { classes, Empty, Loaded, Segmented } from "@/components/ui";
import { momentLabel, timeLabel } from "@/lib/clock";
import { number, won } from "@/lib/format";
import { usePaged } from "@/lib/paged";
import type { Order } from "@/lib/types";
import { cancelOrder, isOpen, OPEN_STATUSES, ORDER_STATUS } from "@/stock/orders";

type Filter = "all" | "open" | "filled" | "ended";
const FILTERS: { value: Filter; label: string; status?: string }[] = [
  { value: "all", label: "모두" }, { value: "open", label: "기다리는 중", status: OPEN_STATUSES }, { value: "filled", label: "체결", status: "filled" }, { value: "ended", label: "취소·거절", status: "cancelled,rejected" },
];
const PAGE = 50;

/** 날짜와 상태로 거르고 취소한다(FE-MY-02). 고른 것은 주소에 남긴다. */
export function Orders() {
  const [search, setSearch] = useSearchParams();
  const filter = FILTERS.find((item) => item.value === search.get("status")) ?? FILTERS[0];
  const day = search.get("day");
  const days = useMarketDays().data?.days.map((item) => item.day) ?? [];
  const { items, more, busy, loadMore, query } = usePaged<Order>("/api/orders", { day: day ?? undefined, status: filter.status, limit: PAGE }, ({ orders }: { orders: Order[] }) => orders, (order) => order.id);
  const change = (patch: Record<string, string | null>) => setSearch((now) => {
    for (const [name, value] of Object.entries(patch)) {
      if (value === null) now.delete(name);
      else now.set(name, value);
    }
    return now;
  }, { replace: true });
  const latest = days.at(-1);
  return (
    <section className="card card-pad">
      <div className="table-tools">
        <Segmented label="주문의 상태" value={filter.value} options={FILTERS} onChange={(value) => change({ status: value === "all" ? null : value })} />
        <span className="grow" />
        {day ? (
          <>
            <DayPicker value={day} days={days} onChange={(next) => change({ day: next })} />
            <button type="button" className="button small" onClick={() => change({ day: null })}>모든 날짜</button>
          </>
        ) : <button type="button" className="button small" disabled={!latest} onClick={() => change({ day: latest ?? null })}>날짜 고르기</button>}
      </div>
      <Loaded query={query} rows={6}>
        {() => (items.length === 0 ? (
          <Empty title={filter.value === "all" && !day ? "아직 낸 주문이 없어요" : "조건에 맞는 주문이 없어요"}>{filter.value === "all" && !day ? "종목 화면의 주문 창에서 내거나 매매 전략을 켜면 여기에 쌓여요." : "날짜나 상태를 바꿔 보세요."}</Empty>
        ) : (
          <>
            <OrderTable orders={items} />
            {more && <button type="button" className="button small more" disabled={busy} onClick={loadMore}>옛 주문 더 보기</button>}
          </>
        ))}
      </Loaded>
    </section>
  );
}

function OrderTable({ orders }: { orders: Order[] }) {
  const [opened, setOpened] = useState<number | null>(null);
  return (
    <div className="table-scroll">
      <table className="table orders-table">
        <thead><tr><th>주문한 때</th><th>종목</th><th>구분</th><th className="num">주문 가격</th><th className="num">체결 / 주문</th><th className="num">평균 체결가</th><th>상태</th><th><span className="visually-hidden">할 일</span></th></tr></thead>
        <tbody>
          {orders.map((order) => {
            const status = ORDER_STATUS[order.status];
            const open = opened === order.id;
            return [
              <tr key={order.id}>
                <td>{momentLabel(order.ordered_t)}<small>{order.source === "strategy" ? order.strategy_name ?? "매매 전략" : "직접 낸 주문"}</small></td>
                <td><Link to={`/stock/${order.code}`}><StockName code={order.code} name={order.name} size={28} /></Link></td>
                <td><b className={order.side === "buy" ? "up" : "down"}>{order.side === "buy" ? "매수" : "매도"}</b><small>{order.order_type === "market" ? "시장가" : "지정가"}{order.trigger_price !== null && ", 조건"}</small></td>
                <td className="num">{order.order_type === "market" ? "시장가" : won(order.limit_price)}{order.trigger_price !== null && <small>{won(order.trigger_price)}에 닿으면</small>}</td>
                <td className="num">{number(order.filled_shares)} / {number(order.shares)}주</td>
                <td className="num">{won(order.avg_price)}{order.filled_shares > 0 && <small title="수수료와 세금">비용 {won(order.fee + order.tax)}</small>}</td>
                <td>
                  <span className={classes("badge", status.tone)}>{status.label}</span>
                  {order.reason && <small className="order-reason">{order.reason}</small>}
                </td>
                <td>
                  <div className="row-actions">
                    {isOpen(order) && <button type="button" className="button small danger" onClick={() => void cancelOrder(order)}>취소</button>}
                    {order.fills.length > 1 && <button type="button" className="icon-button" aria-expanded={open} aria-label={`체결 ${order.fills.length}번 ${open ? "접기" : "보기"}`} title={`나눠 체결된 ${order.fills.length}번`} onClick={() => setOpened(open ? null : order.id)}><Icon name={open ? "up" : "down"} size={16} /></button>}
                  </div>
                </td>
              </tr>,
              open && (
                <tr key={`${order.id}-fills`} className="fills-row"><td colSpan={8}><ul>{order.fills.map((fill, index) => <li key={index}><span className="muted">{timeLabel(fill.t, true)}</span> {won(fill.price)}에 <b>{number(fill.shares)}주</b></li>)}</ul></td></tr>
              ),
            ];
          })}
        </tbody>
      </table>
    </div>
  );
}

import { confirmAction } from "@/components/ui";
import { api, reasonOf, withParams } from "@/lib/api";
import { number } from "@/lib/format";
import { invalidate, useQuery } from "@/lib/query";
import { showToast } from "@/lib/toast";
import type { Constitution, Order, OrderStatus } from "@/lib/types";
import { useUser } from "@/lib/user";
import { KEYS } from "@/lib/user-socket";

// 주문의 목록과 취소. 종목 화면과 내 투자가 함께 쓴다.

export const ORDER_STATUS: Record<OrderStatus, { label: string; tone: string }> = {
  armed: { label: "조건을 기다림", tone: "orange" },
  waiting: { label: "기다리는 중", tone: "" },
  partial: { label: "일부 체결", tone: "orange" },
  filled: { label: "체결", tone: "green" },
  cancelled: { label: "취소", tone: "" },
  rejected: { label: "거절", tone: "up" },
};
/** 아직 끝나지 않은 주문의 상태. 서버는 쉼표로 여럿을 받는다. */
export const OPEN_STATUSES = "armed,waiting,partial";
export const isOpen = (order: Order): boolean => OPEN_STATUSES.split(",").includes(order.status);

export interface OrdersAnswer { orders: Order[]; more: boolean }

export function useOrders(params: { code?: string; day?: string; status?: string; limit?: number }, on = true) {
  const user = useUser();
  const path = withParams("/api/orders", params);
  return useQuery<OrdersAnswer>(user && on ? path : null, () => api.get<OrdersAnswer>("/api/orders", params));
}

export function useConstitution() {
  const user = useUser();
  return useQuery<Constitution>(user ? KEYS.constitution : null, () => api.get<Constitution>(KEYS.constitution), { fresh: 5_000, every: 60_000 });
}

export function afterOrder(): void {
  invalidate((key) => key.startsWith("/api/orders") || key === KEYS.account || key === KEYS.constitution);
}

export async function cancelOrder(order: Order): Promise<void> {
  const left = order.shares - order.filled_shares;
  const yes = await confirmAction({
    title: "주문을 취소할까요?", yes: "취소하기", danger: true,
    body: `${order.name} ${order.side === "buy" ? "매수" : "매도"} 주문에서 아직 체결되지 않은 ${number(left)}주를 취소해요.`,
  });
  if (!yes) return;
  try {
    await api.delete(`/api/orders/${order.id}`);
    showToast("주문을 취소했어요.", "good");
  } catch (error) {
    showToast(reasonOf(error), "bad");
  }
  afterOrder();
}

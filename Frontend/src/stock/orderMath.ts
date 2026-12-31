import { snapPrice, stepPrice, tickSize } from "@/lib/format";
import type { OrderRequest, Side } from "@/lib/types";

// 주문 창의 셈. 마지막 판단은 서버가 한다. 여기서는 칸을 채워 주기만 한다.

const FEE_ROOM = 1.0002; // 수수료만큼 돈을 남겨 둔다

/** 이 돈으로 살 수 있는 수량. */
export function buyableShares(cash: number | null | undefined, price: number | null): number | null {
  if (cash === null || cash === undefined || !price || price <= 0) return null;
  return Math.max(0, Math.floor(cash / (price * FEE_ROOM)));
}

/** 총 금액으로 셈한 수량. */
export function sharesFor(total: number | null, price: number | null): number | null {
  if (total === null || !price || price <= 0) return null;
  return Math.floor(total / price);
}

/** 가진 것 가운데 몇 %. 0보다 많이 가졌으면 1주는 준다. */
export function ratioShares(most: number | null, ratio: number): number | null {
  if (most === null) return null;
  return most > 0 ? Math.max(1, Math.floor(most * ratio)) : 0;
}

/** 시장가로 살 때 수량을 셈하는 가격. 체결되는 사이 오를 수 있어 두 호가 위로 잡는다. */
export function marketBuyPrice(price: number | null): number | null {
  return price ? stepPrice(stepPrice(price, 1), 1) : null;
}

export interface OrderDraft {
  code: string; side: Side; type: "limit" | "market"; price: number | null; shares: number | null;
  conditional: boolean; trigger: number | null;
}

/** 주문을 낼 수 없는 까닭. 낼 수 있으면 null. */
export function orderProblem(draft: OrderDraft, room: { most: number | null; upper: number | null; lower: number | null }): string | null {
  const { side, type, price, shares, conditional, trigger } = draft;
  if (conditional && trigger === null) return "주문을 낼 조건 가격을 적어 주세요.";
  if (type === "limit" && price === null) return "가격을 적어 주세요.";
  if (type === "limit" && price !== null) {
    if (room.upper !== null && price > room.upper) return `상한가 ${room.upper.toLocaleString("ko-KR")}원보다 높은 가격이에요.`;
    if (room.lower !== null && price < room.lower) return `하한가 ${room.lower.toLocaleString("ko-KR")}원보다 낮은 가격이에요.`;
  }
  if (shares === null || shares <= 0) return "수량을 적어 주세요.";
  // 조건 주문은 나중에 나가므로 그때의 돈으로 가린다.
  if (!conditional && room.most !== null && shares > room.most) {
    return side === "buy" ? `지금 살 수 있는 수량은 ${room.most.toLocaleString("ko-KR")}주예요.` : `지금 팔 수 있는 수량은 ${room.most.toLocaleString("ko-KR")}주예요.`;
  }
  return null;
}

export function toRequest(draft: OrderDraft): OrderRequest {
  return {
    code: draft.code, side: draft.side, order_type: draft.type, limit_price: draft.type === "limit" ? draft.price : null,
    shares: draft.shares ?? 0, trigger_price: draft.conditional ? draft.trigger : null,
  };
}

export { snapPrice, stepPrice, tickSize };

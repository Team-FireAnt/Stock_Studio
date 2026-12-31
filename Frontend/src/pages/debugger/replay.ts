import { conditionReader } from "@/alchemy/conditions";
import type { Bars } from "@/lib/bars";
import { dayOf } from "@/lib/clock";
import { number, won } from "@/lib/format";
import type { BacktestResult, ConditionCard, ConditionValue, Side, StrategyOrder, Trade } from "@/lib/types";
import { nearText, unfilledText } from "@/strategy/results";

// 저장된 백테스트 결과로 한 종목의 지난 일을 되짚는다(FE-DBG-02). 화면을 모르는 계산만 둔다.
// 때는 모두 봉의 자리(`at`)로 다룬다. 주문은 봉이 끝난 때 내고 체결은 그 뒤의 봉에서 된다.

export type EventKind = "filled" | "failed" | "ordered";
export interface OrderEvent { at: number; kind: EventKind; order: StrategyOrder }
const ORDER_IN_BAR: Record<EventKind, number> = { filled: 0, failed: 1, ordered: 2 }; // 체결은 봉의 처음에, 주문은 봉의 끝에 있다

/** 이 종목의 주문과 체결을 일어난 차례대로. */
export function eventsOf(orders: StrategyOrder[], code: string, bars: Bars): OrderEvent[] {
  const last = bars.length - 1;
  if (last < 0) return [];
  const barAt = (t: number) => Math.min(last, bars.lowerBound(t));
  const events: OrderEvent[] = [];
  for (const order of orders) {
    if (order.code !== code) continue;
    const ordered = barAt(order.ordered_t);
    events.push({ at: ordered, kind: "ordered", order });
    if (order.filled_t !== null) events.push({ at: barAt(order.filled_t), kind: "filled", order });
    else if (order.unfilled !== null) events.push({ at: failedAt(order, ordered), kind: "failed", order });
  }
  return events.sort((a, b) => a.at - b.at || ORDER_IN_BAR[a.kind] - ORDER_IN_BAR[b.kind] || a.order.ordered_t - b.order.ordered_t);

  function failedAt(order: StrategyOrder, ordered: number): number {
    if (order.unfilled === "end_of_data") return last;
    if (order.unfilled === "expired" && order.expires_t !== null) return Math.max(ordered, barAt(order.expires_t));
    return Math.min(last, ordered + 1); // 나머지는 체결하려던 다음 봉에서 드러난다
  }
}

export interface Holding { shares: number; average: number }

/** 이 봉이 끝났을 때의 보유(FE-VM-12). 없으면 null. */
export function holdingAt(events: OrderEvent[], at: number): Holding | null {
  let shares = 0;
  let cost = 0;
  for (const { kind, order, at: place } of events) {
    if (place > at) break;
    if (kind !== "filled" || order.price === null) continue;
    if (order.side === "buy") {
      shares += order.shares;
      cost += order.shares * order.price;
    } else {
      const left = Math.max(0, shares - order.shares);
      cost = shares > 0 ? (cost * left) / shares : 0;
      shares = left;
    }
  }
  return shares > 0 ? { shares, average: cost / shares } : null;
}

/** 다음 주문이나 체결이 있는 봉. 없으면 null. */
export const nextEvent = (events: OrderEvent[], at: number): number | null => events.find((event) => event.at > at)?.at ?? null;

export interface Moments {
  /** 사기로 한 봉. 주문을 찾지 못하면 null이다. */
  before: number | null;
  buy: number;
  /** 판 봉. 끝까지 들고 있었으면 null이다. */
  sell: number | null;
  buyOrder: StrategyOrder | null;
  sellOrder: StrategyOrder | null;
}

/** 거래의 세 순간: 매수 직전, 매수, 매도(FE-DBG-03). */
export function momentsOf(result: Pick<BacktestResult, "orders">, trade: Trade, bars: Bars): Moments {
  const mine = result.orders.filter((order) => order.code === trade.code && order.filled_t !== null);
  const buyOrder = mine.find((order) => order.side === "buy" && order.filled_t === trade.buy_t) ?? null;
  const sellOrder = trade.sell_t === null ? null : mine.find((order) => order.side === "sell" && (order.trade_no === trade.no || (order.trade_no === null && order.filled_t === trade.sell_t))) ?? null;
  const barAt = (t: number) => Math.min(bars.length - 1, bars.lowerBound(t));
  return {
    before: buyOrder ? barAt(buyOrder.ordered_t) : null, buy: barAt(trade.buy_t), sell: trade.sell_t === null ? null : barAt(trade.sell_t), buyOrder, sellOrder,
  };
}

/** 이 봉까지 알 수 있는 주문의 상태. 뒤에 체결될 것은 아직 기다리는 중이다(FE-DBG-06). */
export function ordersKnownAt(events: OrderEvent[], at: number): StrategyOrder[] {
  const ended = new Set(events.filter((event) => event.at <= at && event.kind !== "ordered").map((event) => event.order));
  return events.filter((event) => event.kind === "ordered" && event.at <= at).map(({ order }) => (
    ended.has(order) ? order : { ...order, filled_t: null, price: null, fee: null, tax: null, unfilled: null, trade_no: null }
  )).reverse();
}

const DID: Record<Side, string> = { buy: "샀어요", sell: "팔았어요" };

/** 이 봉에서 한 일을 문장으로. */
export function sentenceOf({ kind, order }: OrderEvent): string {
  const count = `${number(order.shares)}주`;
  if (kind === "ordered") {
    const why = order.reason === "stop_loss" ? "손절 기준에 닿아" : order.side === "buy" ? "조건이 맞아" : "파는 조건이 맞아";
    const limit = order.order_type === "limit" && order.limit_price !== null ? `지정가 ${won(order.limit_price)}에 ` : "";
    return `${why} ${count}를 ${limit}${order.side === "buy" ? "사기로" : "팔기로"} 했어요.`;
  }
  if (kind === "failed") return `${count} ${order.side === "buy" ? "매수" : "매도"} 주문이 체결되지 않았어요. ${[unfilledText(order.unfilled ?? ""), nearText(order)].filter(Boolean).join(". ")}.`;
  return `${count}를 ${order.order_type === "limit" ? "지정가 주문으로" : "이 봉의 시가"} ${won(order.price)}에 ${DID[order.side]}.`;
}

/** 신호가 난 가격과 체결 가격의 차이. 모르면 null. */
export function slippageOf(order: StrategyOrder): string | null {
  if (order.filled_t === null || order.price === null || order.signal_price === null) return null;
  const gap = order.price - order.signal_price;
  const how = gap === 0 ? "신호가 난 가격 그대로" : `신호가 난 가격보다 ${won(Math.abs(gap))} ${gap > 0 ? "비싸게" : "싸게"}`;
  return `${how} ${won(order.price)}에 ${DID[order.side]}.${order.order_type === "market" ? ` 주문을 낸 다음 봉의 시가에 ${DID[order.side]}.` : ""}`;
}

// ------------------------------------------------------------------ 조건

export interface JudgedCondition extends ConditionValue {
  side: Side | null;
  /** 저장된 값인지, 브라우저가 계산한 값인지. */
  stored: boolean;
}

/**
 * 멈춘 봉의 조건 값. 주문을 낸 봉이면 저장된 값이 계산한 값을 이긴다(FE-DBG-04).
 * 사는 조건인지 파는 조건인지는 카드가 안다. 양쪽에 쓴 조건은 양쪽에 나오고, 표시에만 쓴 조건은 `side`가 null이다.
 */
export function judgedConditions(computed: ConditionValue[] | null, cards: ConditionCard[], ordered: StrategyOrder[], source: string): JudgedCondition[] {
  const read = conditionReader(source);
  const rules = cards.filter((card) => card.kind === "buy" || card.kind === "sell").map((card) => ({ side: card.kind as Side, key: read(card.text) }));
  const values = (computed ?? []).map((value) => ({ value, key: read(value.text) }));
  const out: JudgedCondition[] = rules.flatMap(({ side, key }) => {
    const found = values.find((item) => item.key === key);
    return found ? [{ ...found.value, side, stored: false }] : [];
  });
  for (const { value, key } of values) if (!rules.some((rule) => rule.key === key)) out.push({ ...value, side: null, stored: false });
  for (const order of ordered) {
    if (order.reason === "stop_loss") continue; // 손절은 전략의 조건이 아니다(FE-DBG-05)
    const used = new Set<number>();
    for (const condition of order.conditions) {
      const place = out.findIndex((item, index) => !used.has(index) && item.text === condition.text && (item.side === null || item.side === order.side));
      const next = { ...condition, side: order.side, stored: true };
      if (place < 0) out.push(next);
      else out[place] = next;
      used.add(place < 0 ? out.length - 1 : place);
    }
  }
  return out;
}

/** 손절 기준(%). 손절이 없는 코드면 null이다. */
export function stopLossOf(cards: ConditionCard[]): number | null {
  const value = Number(cards.find((card) => card.kind === "stop_loss")?.values[0]?.text);
  return value > 0 ? value : null;
}

export interface MarketThen {
  name: string;
  value: number;
  change: number | null;
  /** 그날의 지수가 아직 나오지 않아 앞선 날의 마감 값이면 그날. 지수는 정규장에만 나온다. */
  closedDay: string | null;
}

/** 멈춘 때까지 나온 마지막 지수. */
export function marketThen(indexes: { name: string; bars: Bars }[], t: number): MarketThen[] {
  return indexes.flatMap(({ name, bars }) => {
    const index = bars.lowerBound(t + 1) - 1;
    if (index < 0) return [];
    const before = bars.prevClose[index];
    const day = dayOf(bars.t[index] - 1);
    return [{ name, value: bars.close[index], change: before > 0 ? ((bars.close[index] - before) / before) * 100 : null, closedDay: day === dayOf(t - 1) ? null : day }];
  });
}

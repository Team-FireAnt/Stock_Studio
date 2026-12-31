import { describe, expect, it } from "vitest";
import { Bars } from "@/lib/bars";
import { dayStart } from "@/lib/clock";
import type { ConditionCard, ConditionValue, StrategyOrder, Trade } from "@/lib/types";
import { eventsOf, holdingAt, judgedConditions, marketThen, momentsOf, nextEvent, ordersKnownAt, sentenceOf, slippageOf, stopLossOf } from "./replay";

const CODE = "990010";
const MINUTE = 60;
/** 1분봉 열 개. 끝난 시각은 60, 120, … 600초다. */
const bars = Bars.from(Array.from({ length: 10 }, (_, index) => [(index + 1) * MINUTE, 100, 100, 100, 100, 1, 100, "regular", 100]));
const order = (side: "buy" | "sell", ordered: number, filled: number | null, more: Partial<StrategyOrder> = {}): StrategyOrder => ({
  code: CODE, side, shares: 10, reason: "strategy", order_type: "market", limit_price: null, expires_t: null, ordered_t: ordered * MINUTE,
  signal_price: 1000, filled_t: filled === null ? null : filled * MINUTE, price: filled === null ? null : 1000, fee: 1, tax: 0, unfilled: null, trade_no: null, conditions: [], ...more,
});
const condition = (text: string, passed: boolean | null = true, left = 1): ConditionValue => ({ text, left, right: 2, unit: "", passed });

describe("주문의 시간표", () => {
  const buy = order("buy", 2, 3);
  const sell = order("sell", 5, 6, { trade_no: 1 });
  const again = order("buy", 6, 7);
  const events = eventsOf([again, sell, buy, order("buy", 1, 2, { code: "990020" })], CODE, bars);

  it("다른 종목은 빼고 일어난 차례대로 놓는다. 한 봉에서는 체결이 새 주문보다 먼저다", () => {
    expect(events.map((event) => [event.at, event.kind, event.order.side])).toEqual([
      [1, "ordered", "buy"], [2, "filled", "buy"], [4, "ordered", "sell"], [5, "filled", "sell"], [5, "ordered", "buy"], [6, "filled", "buy"],
    ]);
  });

  it("다음 주문까지는 지금보다 뒤의 첫 일로 간다", () => {
    expect(nextEvent(events, 0)).toBe(1);
    expect(nextEvent(events, 1)).toBe(2);
    expect(nextEvent(events, 2)).toBe(4);
    expect(nextEvent(events, 6)).toBeNull();
  });

  it("체결되지 않은 주문은 까닭에 따라 드러나는 봉이 다르다", () => {
    const at = (more: Partial<StrategyOrder>) => eventsOf([order("buy", 2, null, more)], CODE, bars).find((event) => event.kind === "failed")?.at;
    expect(at({ unfilled: "no_cash" })).toBe(2);
    expect(at({ unfilled: "end_of_data" })).toBe(9);
    expect(at({ unfilled: "expired", expires_t: 5 * MINUTE })).toBe(4);
    expect(eventsOf([order("buy", 10, null, { unfilled: "no_price" })], CODE, bars).at(-1)?.at).toBe(9); // 마지막 봉보다 뒤로 가지 않는다
  });

  it("거래의 세 순간을 찾는다", () => {
    const trade = { no: 1, code: CODE, buy_t: 3 * MINUTE, sell_t: 6 * MINUTE } as Trade;
    expect(momentsOf({ orders: [again, sell, buy] }, trade, bars)).toEqual({ before: 1, buy: 2, sell: 5, buyOrder: buy, sellOrder: sell });
    expect(momentsOf({ orders: [buy] }, { ...trade, sell_t: null }, bars)).toMatchObject({ before: 1, buy: 2, sell: null, sellOrder: null });
    expect(momentsOf({ orders: [] }, trade, bars)).toMatchObject({ before: null, buy: 2, sell: 5 });
  });

  it("뒤에 일어날 체결은 아직 기다리는 중으로 보인다", () => {
    expect(ordersKnownAt(events, 0)).toEqual([]);
    expect(ordersKnownAt(events, 1)).toMatchObject([{ side: "buy", filled_t: null, price: null, fee: null }]);
    expect(ordersKnownAt(events, 5).map((item) => [item.side, item.filled_t])).toEqual([["buy", null], ["sell", 6 * MINUTE], ["buy", 3 * MINUTE]]);
    expect(buy.filled_t).toBe(3 * MINUTE); // 결과는 건드리지 않는다
  });
});

describe("보유", () => {
  it("산 만큼 늘고 평균 단가는 수량으로 가중한다. 판 만큼 줄어도 단가는 그대로다", () => {
    const events = eventsOf([order("buy", 1, 2, { price: 1000 }), order("buy", 3, 4, { shares: 30, price: 2000 }), order("sell", 5, 6, { shares: 20 }), order("sell", 7, 8, { shares: 20 })], CODE, bars);
    expect(holdingAt(events, 0)).toBeNull();
    expect(holdingAt(events, 1)).toEqual({ shares: 10, average: 1000 });
    expect(holdingAt(events, 3)).toEqual({ shares: 40, average: 1750 });
    expect(holdingAt(events, 5)).toEqual({ shares: 20, average: 1750 });
    expect(holdingAt(events, 9)).toBeNull();
  });
});

describe("문장", () => {
  it("한 일을 적는다", () => {
    const say = (kind: "ordered" | "filled" | "failed", item: StrategyOrder) => sentenceOf({ at: 0, kind, order: item });
    expect(say("ordered", order("buy", 1, 2))).toBe("조건이 맞아 10주를 사기로 했어요.");
    expect(say("ordered", order("sell", 1, 2, { reason: "stop_loss" }))).toBe("손절 기준에 닿아 10주를 팔기로 했어요.");
    expect(say("ordered", order("buy", 1, 2, { order_type: "limit", limit_price: 990 }))).toBe("조건이 맞아 10주를 지정가 990원에 사기로 했어요.");
    expect(say("filled", order("buy", 1, 2, { price: 87_300 }))).toBe("10주를 이 봉의 시가 87,300원에 샀어요.");
    expect(say("filled", order("sell", 1, 2, { order_type: "limit", price: 87_300 }))).toBe("10주를 지정가 주문으로 87,300원에 팔았어요.");
    expect(say("failed", order("buy", 1, null, { unfilled: "no_cash" }))).toBe("10주 매수 주문이 체결되지 않았어요. 돈이 모자랐어요.");
  });

  it("신호가 난 가격과 견준다. 모르면 말하지 않는다", () => {
    expect(slippageOf(order("buy", 1, 2))).toBe("신호가 난 가격 그대로 1,000원에 샀어요. 주문을 낸 다음 봉의 시가에 샀어요.");
    expect(slippageOf(order("buy", 1, 2, { price: 1010 }))).toContain("10원 비싸게 1,010원에");
    expect(slippageOf(order("sell", 1, 2, { price: 995, order_type: "limit" }))).toBe("신호가 난 가격보다 5원 싸게 995원에 팔았어요.");
    expect(slippageOf(order("buy", 1, 2, { signal_price: null }))).toBeNull();
    expect(slippageOf(order("buy", 1, null))).toBeNull();
  });
});

describe("조건", () => {
  const card = (kind: string, text: string, value = "3"): ConditionCard => ({ kind, text, values: [{ text: value, unit: "%", line: 1, column: 1, end_line: 1, end_column: 2 }] });
  const cards = [card("stop_loss", "손절"), card("buy", "close > sma(close, 20)"), card("buy", "volume > 100"), card("sell", "position.return_pct >= 5%")];

  const source = "average = sma(close, 20)";

  it("카드와 견주어 사는 조건과 파는 조건을 가른다. 변수를 쓴 코드는 글이 달라도 된다", () => {
    const judged = judgedConditions([condition("close > average"), condition("volume > 100", false), condition("position.return_pct >= 5%", null)], cards, [], source);
    expect(judged.map((item) => [item.side, item.passed, item.stored])).toEqual([["buy", true, false], ["buy", false, false], ["sell", null, false]]);
  });

  it("표시에만 쓴 조건이 섞여 있어도 짝을 틀리지 않고, 양쪽에 쓴 조건은 양쪽에 보인다", () => {
    const both = [card("buy", "volume > 100"), card("sell", "volume > 100"), card("sell", "close > sma(close, 20)")];
    const judged = judgedConditions([condition("high > 5"), condition("volume > 100", false), condition("close > average", true)], both, [], source);
    expect(judged.map((item) => [item.side, item.text, item.passed])).toEqual([
      ["buy", "volume > 100", false], ["sell", "volume > 100", false], ["sell", "close > average", true], [null, "high > 5", true],
    ]);
  });

  it("주문을 낸 봉에서는 저장된 값이 계산한 값을 이긴다", () => {
    const stored = order("buy", 1, 2, { conditions: [condition("close > average", true, 9), condition("volume > 100", true, 8)] });
    const judged = judgedConditions([condition("close > average", false), condition("volume > 100", false), condition("position.return_pct >= 5%", false)], cards, [stored], source);
    expect(judged.map((item) => [item.left, item.passed, item.stored])).toEqual([[9, true, true], [8, true, true], [1, false, false]]);
  });

  it("같은 글의 조건이 두 번 나오면 하나씩 짝지운다", () => {
    const twice = [card("buy", "a > 1"), card("buy", "a > 1")];
    const stored = order("buy", 1, 2, { conditions: [condition("a > 1", true, 5), condition("a > 1", true, 6)] });
    expect(judgedConditions([condition("a > 1"), condition("a > 1")], twice, [stored], source).map((item) => item.left)).toEqual([5, 6]);
  });

  it("계산하지 못했어도 저장된 값은 보여 주고, 손절 주문은 조건으로 치지 않는다", () => {
    const stored = order("sell", 1, 2, { conditions: [condition("position.return_pct >= 5%")] });
    expect(judgedConditions(null, cards, [stored], source)).toMatchObject([{ side: "sell", stored: true }]);
    expect(judgedConditions(null, cards, [{ ...stored, reason: "stop_loss" }], source)).toEqual([]);
  });

  it("손절 기준은 카드에서 읽는다", () => {
    expect(stopLossOf(cards)).toBe(3);
    expect(stopLossOf([card("buy", "a")])).toBeNull();
  });
});

describe("그때의 시장", () => {
  const close = dayStart("2026-12-14") + 15.5 * 3600;
  const open = dayStart("2026-12-15") + 9 * 3600 + MINUTE;
  const index = [{ name: "코스피", bars: Bars.from([[close, 100, 100, 100, 99, 0, 0, "regular", 100], [open, 99, 101, 99, 101, 0, 0, "regular", 99]]) }];

  it("장이 끝난 뒤에도 그날의 마지막 값이다", () => {
    expect(marketThen(index, close + 3600)).toEqual([{ name: "코스피", value: 99, change: -1, closedDay: null }]);
  });

  it("다음 날 정규장이 열리기 전에는 앞선 날의 마감 값이라고 알린다", () => {
    expect(marketThen(index, open - MINUTE)).toMatchObject([{ value: 99, closedDay: "2026-12-14" }]);
    expect(marketThen(index, open)).toMatchObject([{ value: 101, closedDay: null }]);
  });

  it("아직 아무 값도 없으면 없다", () => {
    expect(marketThen(index, close - MINUTE)).toEqual([]);
  });
});

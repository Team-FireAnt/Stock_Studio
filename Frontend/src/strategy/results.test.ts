import { describe, expect, it } from "vitest";
import type { Trade } from "@/lib/types";
import { filledOf, ordersOf } from "@/vm/run";
import { sortEvents } from "./preview";
import { fillLabel, nearText, sortTrades, unfilledText } from "./results";

const trade = (no: number, values: Partial<Trade>) => ({ no, code: `99${no}`, exit: "sell", buy_price: 100, sell_price: 110, shares: 1, pnl: 0, ...values }) as Trade;

describe("거래 표", () => {
  const trades = [trade(1, { pnl: 300 }), trade(2, { pnl: null, exit: "open" }), trade(3, { pnl: -200, exit: "stop_loss" }), trade(4, { pnl: 300, exit: "take_profit" })];
  const numbers = (list: Trade[]) => list.map((item) => item.no);

  it("모르는 값은 어느 쪽으로 정렬해도 뒤에 두고, 같으면 번호대로 둔다", () => {
    expect(numbers(sortTrades(trades, "pnl", true))).toEqual([1, 4, 3, 2]);
    expect(numbers(sortTrades(trades, "pnl", false))).toEqual([3, 1, 4, 2]);
  });
  it("판 방법은 화면에 적는 말의 가나다순이다", () => {
    expect(sortTrades(trades, "exit", false).map((item) => item.exit)).toEqual(["open", "stop_loss", "take_profit", "sell"]);
  });
  it("받은 목록은 고치지 않는다", () => {
    sortTrades(trades, "no", true);
    expect(numbers(trades)).toEqual([1, 2, 3, 4]);
  });
  it("체결되지 않은 까닭을 말로 적고, 모르는 까닭은 그대로 보인다", () => {
    expect(unfilledText("no_cash")).toBe("돈이 모자랐어요");
    expect(unfilledText("new_reason")).toBe("new_reason");
    // VM(명세 5.6)과 서비스 서버가 지금 보내는 것
    const sent = [
      "no_price", "end_of_data", "halted", "no_cash", "no_shares", "first_bar", "expired", "invalid_price", "price_limit", "cancelled", "blocked", "closed",
      "stale_data", "no_market", "not_found", "bad_input",
    ];
    expect(sent.filter((reason) => unfilledText(reason) === reason)).toEqual([]);
  });
  it("호가 단위에 맞지 않은 지정가에는 가까운 맞는 가격을 함께 적는다", () => {
    expect(nearText({ near_prices: [50_000, 50_100] })).toBe("맞는 가격은 50,000원이나 50,100원이에요");
    expect(nearText({ near_prices: [null, 1] })).toBe("맞는 가격은 1원이에요");
    expect(nearText({ near_prices: [null, null] })).toBeNull();
    expect(nearText({})).toBeNull();
  });
});

it("켜 둔 전략의 체결은 아직 오지 않은 시각으로 적지 않는다", () => {
  const end = Date.UTC(2026, 11, 30, 0, 42) / 1000; // 09:41:01에 체결되면 09:42에 끝나는 봉의 시각이 온다
  expect(fillLabel(end, true)).toContain("09:41");
  expect(fillLabel(end, false)).toContain("09:42");
});

it("미리 보기의 표시와 체결된 주문을 시각 순서로 섞는다. 체결되지 않은 주문은 넣지 않는다", () => {
  const orders = [
    { ordered_t: 25, filled_t: 30, side: "sell", shares: 1_000, price: 1, unfilled: null },
    { ordered_t: 5, filled_t: 10, side: "buy", shares: 10, price: 1, unfilled: null },
    { ordered_t: 15, filled_t: null, side: "buy", shares: 3, price: null, unfilled: "expired" },
  ] as never;
  const events = sortEvents([{ t: 20, label: "돌파" }] as never, filledOf(orders));
  expect(events).toEqual([{ t: 10, kind: "buy", label: "매수 10주" }, { t: 20, kind: "mark", label: "돌파" }, { t: 30, kind: "sell", label: "매도 1,000주" }]);
});

it("orders를 주기 전의 VM이 준 체결은 같은 모양의 주문으로 옮긴다", () => {
  const old = ordersOf({ fills: [{ t: 10, side: "buy", shares: 10, price: 500 }] } as never, "990001");
  expect(filledOf(old).map((order) => [order.code, order.filled_t, order.side, order.shares, order.price])).toEqual([["990001", 10, "buy", 10, 500]]);
  expect(ordersOf({ orders: [], fills: [{ t: 10, side: "buy", shares: 10, price: 500 }] } as never)).toEqual([]);
});

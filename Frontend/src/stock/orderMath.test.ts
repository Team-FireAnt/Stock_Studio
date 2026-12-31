import { describe, expect, it } from "vitest";
import { buyableShares, marketBuyPrice, orderProblem, ratioShares, sharesFor, toRequest, type OrderDraft } from "./orderMath";

const draft: OrderDraft = { code: "990010", side: "buy", type: "limit", price: 71_000, shares: 10, conditional: false, trigger: null };
const room = { most: 20, upper: 92_300, lower: 49_700 };

describe("주문 창의 셈", () => {
  it("수수료를 낼 돈을 남기고 살 수 있는 수량을 센다", () => {
    expect(buyableShares(710_000, 71_000)).toBe(9);
    expect(buyableShares(711_000, 71_000)).toBe(10);
    expect(buyableShares(null, 71_000)).toBeNull();
    expect(buyableShares(1_000, null)).toBeNull();
  });
  it("비율 단추는 하나라도 있으면 1주부터 준다", () => {
    expect(ratioShares(3, 0.1)).toBe(1);
    expect(ratioShares(100, 0.25)).toBe(25);
    expect(ratioShares(0, 1)).toBe(0);
    expect(ratioShares(null, 1)).toBeNull();
  });
  it("총 금액으로 수량을 센다", () => {
    expect(sharesFor(1_000_000, 71_000)).toBe(14);
    expect(sharesFor(1_000, 71_000)).toBe(0);
  });
  it("시장가로 살 때는 두 호가 위로 셈한다", () => {
    expect(marketBuyPrice(71_000)).toBe(71_200);
    expect(marketBuyPrice(1_999)).toBe(2_005);
  });
  it("낼 수 없는 까닭을 말한다", () => {
    expect(orderProblem(draft, room)).toBeNull();
    expect(orderProblem({ ...draft, shares: 21 }, room)).toContain("20주");
    expect(orderProblem({ ...draft, side: "sell", shares: 21 }, room)).toContain("팔 수 있는");
    expect(orderProblem({ ...draft, price: 100_000 }, room)).toContain("상한가");
    expect(orderProblem({ ...draft, price: null }, room)).toContain("가격");
    expect(orderProblem({ ...draft, type: "market", price: null }, room)).toBeNull();
    expect(orderProblem({ ...draft, conditional: true }, room)).toContain("조건 가격");
    expect(orderProblem({ ...draft, conditional: true, trigger: 70_000, shares: 21 }, room)).toBeNull();
  });
  it("시장가 주문에는 가격을, 보통 주문에는 조건 가격을 싣지 않는다", () => {
    expect(toRequest({ ...draft, type: "market", trigger: 1 })).toEqual({ code: "990010", side: "buy", order_type: "market", limit_price: null, shares: 10, trigger_price: null });
    expect(toRequest({ ...draft, conditional: true, trigger: 70_000 }).trigger_price).toBe(70_000);
  });
});

import { describe, expect, it } from "vitest";
import type { Quote } from "@/lib/market-socket";
import type { Account, Holding } from "@/lib/types";
import { reprice } from "./reprice";

const holding = (patch: Partial<Holding> = {}): Holding => ({ code: "990010", name: "가나전자", shares: 10, orderable_shares: 10, avg_price: 1000, price: 1000, value: 10_000, pnl: -10, pnl_pct: -0.1, weight_pct: 10, ...patch });
const account = (holdings: Holding[]): Account => ({
  kind: "mock", broker: null, t: 100, start_cash: 100_000, cash: 89_990, orderable_cash: 89_990, stock_value: 10_000, total: 99_990,
  pnl: { today: -10, unrealized: -10, realized: 500 }, holdings,
});
const quote = (price: number | null, t: number | null): Quote => ({ price, t, change_pct: null, volume: null, value: null });

describe("가격을 따라 고친 계좌", () => {
  it("가격이 움직인 만큼만 평가와 손익을 고친다. 현금과 확정 손익은 그대로다", () => {
    const now = reprice(account([holding()]), () => quote(1100, 101));
    expect(now).toMatchObject({ total: 100_990, stock_value: 11_000, cash: 89_990, pnl: { today: 990, unrealized: 990, realized: 500 } });
    expect(now.holdings[0]).toMatchObject({ price: 1100, value: 11_000, pnl: 990 });
    expect(now.holdings[0].pnl_pct).toBeCloseTo((990 / 10_010) * 100, 10);
    expect(now.holdings[0].weight_pct).toBeCloseTo((11_000 / 100_990) * 100, 10);
  });

  it("읽은 때보다 앞선 가격이나 모르는 가격으로는 고치지 않는다", () => {
    const read = account([holding()]);
    for (const old of [quote(1100, 100), quote(1100, 99), quote(null, 101), quote(1100, null), undefined]) expect(reprice(read, () => old)).toBe(read);
  });

  it("서버가 값을 모르는 종목은 모르는 채로 둔다", () => {
    const read = { ...account([holding({ price: null, value: null, pnl: null, pnl_pct: null, weight_pct: null }), holding({ code: "990020" })]), total: null, stock_value: null };
    const now = reprice(read, () => quote(1100, 101));
    expect(now.total).toBeNull();
    expect(now.holdings[0]).toMatchObject({ price: null, value: null, pnl: null, weight_pct: null });
    expect(now.holdings[1]).toMatchObject({ price: 1100, value: 11_000 });
  });
});

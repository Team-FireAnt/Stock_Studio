import { describe, expect, it } from "vitest";
import type { TickRow, TradeStats } from "@/lib/types";
import { groupPrices, TradeTally } from "./tally";

const T = 1_798_592_400; // 10:00:00
const stats: TradeStats = {
  code: "990010", day: "2026-12-30", cum_volume: 100,
  by_price: { columns: [], rows: [[71_000, 40, 20, 0], [71_100, 10, 25, 5]] },
  by_minute: { columns: [], rows: [[T, 50, 45]] },
};
const tick = (cum: number, volume: number, side: TickRow[5], price = 71_000, t = T + 5): TickRow => ["990010", t, price, volume, cum, side, "KRX"];

describe("체결 통계", () => {
  it("이미 센 체결은 다시 더하지 않는다", () => {
    const tally = new TradeTally(stats);
    expect(tally.follow([tick(90, 10, "buy"), tick(100, 10, "buy")])).toBe(true);
    expect(tally.buy).toBe(50);
    expect(tally.follow([tick(100, 10, "buy"), tick(130, 30, "sell")])).toBe(true);
    expect([tally.buy, tally.sell]).toEqual([50, 75]);
    expect(tally.follow([tick(100, 10, "buy"), tick(130, 30, "sell")])).toBe(true);
    expect(tally.sell).toBe(75);
  });
  it("사이의 체결이 빠졌으면 알린다", () => {
    expect(new TradeTally(stats).follow([tick(150, 10, "buy")])).toBe(false);
    expect(new TradeTally(stats).follow([tick(110, 10, "buy"), tick(150, 10, "buy")])).toBe(false);
  });
  it("다음 날 체결은 어제 것에 더하지 않고 다시 세라고 알린다", () => {
    const tally = new TradeTally(stats);
    expect(tally.follow([tick(100, 10, "buy"), tick(300, 200, "buy", 71_000, T + 86_400)])).toBe(false);
    expect(tally.buy).toBe(50);
  });
  it("오늘 것을 센 뒤에 어제 체결만 남아 있으면 더하지 않는다", () => {
    const tally = new TradeTally({ ...stats, day: "2026-12-31", cum_volume: 0, by_price: { columns: [], rows: [] }, by_minute: { columns: [], rows: [] } });
    expect(tally.follow([tick(90, 10, "buy"), tick(100, 10, "sell")])).toBe(true);
    expect([tally.buy, tally.sell]).toEqual([0, 0]);
  });
  it("가격과 분마다 나눠 쌓고, 모르는 쪽은 체결강도에 넣지 않는다", () => {
    const tally = new TradeTally(stats);
    tally.follow([tick(110, 10, "buy", 71_200), tick(120, 10, "unknown"), tick(125, 5, "sell", 71_000, T + 61)]);
    expect(tally.prices.get(71_200)).toEqual({ price: 71_200, buy: 10, sell: 0, unknown: 0 });
    expect(tally.prices.get(71_000)?.unknown).toBe(10);
    expect(tally.minutes).toEqual([[T, 50, 45], [T + 60, 10, 0], [T + 120, 0, 5]]);
    expect(tally.strength).toBeCloseTo(120);
    expect(tally.strengthLine().at(-1)?.[1]).toBeCloseTo(120);
  });
  it("판 체결이 없으면 체결강도를 지어내지 않는다", () => {
    const none = new TradeTally({ ...stats, by_price: { columns: [], rows: [[71_000, 5, 0, 0]] }, by_minute: { columns: [], rows: [] } });
    expect(none.strength).toBeNull();
  });
  it("가격이 많으면 묶어도 수량의 합은 같다", () => {
    const prices = Array.from({ length: 95 }, (_, index) => ({ price: 71_000 + index * 100, buy: 1, sell: 2, unknown: 0 }));
    const groups = groupPrices(prices, () => 100, 30);
    expect(groups.length).toBeLessThanOrEqual(31);
    expect(groups.reduce((sum, group) => sum + group.buy + group.sell, 0)).toBe(95 * 3);
    expect(groups[0].price).toBeGreaterThan(groups[1].price);
  });
});

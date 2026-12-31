import { describe, expect, it } from "vitest";
import type { Constitution, Limits } from "@/lib/types";
import { changesOf, isStricter, limitText, wantedLimits } from "./limits";

const limits: Limits = { daily_buy: 5_000_000, daily_loss: 300_000, order_amount: null, stock_weight_pct: 30, repeat_seconds: 30 };
const data: Constitution = { limits, pending: null, used: { daily_buy: 0, daily_loss: 0 }, blocked: [] };

describe("거래 헌법의 한도", () => {
  it("금액과 비중은 작을수록, 되풀이 시간은 길수록 엄격하다", () => {
    expect(isStricter("daily_buy", 4_000_000, 5_000_000)).toBe(true);
    expect(isStricter("daily_buy", 6_000_000, 5_000_000)).toBe(false);
    expect(isStricter("repeat_seconds", 60, 30)).toBe(true);
    expect(isStricter("repeat_seconds", 10, 30)).toBe(false);
  });

  it("한도를 새로 두면 엄격해진 것이고, 없애면 느슨해진 것이다", () => {
    expect(isStricter("order_amount", 1_000_000, null)).toBe(true);
    expect(isStricter("daily_loss", null, 300_000)).toBe(false);
  });

  it("엄격한 것은 바로, 느슨한 것은 다음 거래일부터로 가른다", () => {
    const changes = changesOf(data, { ...limits, daily_buy: 3_000_000, daily_loss: null, repeat_seconds: 10 });
    expect(changes).toEqual([
      { key: "daily_buy", to: 3_000_000, when: "now" }, { key: "daily_loss", to: null, when: "later" }, { key: "repeat_seconds", to: 10, when: "later" },
    ]);
  });

  it("기다리는 변경이 있으면 그 값과 견주고, 지금 값으로 되돌리면 바로 없앤다", () => {
    const waiting: Constitution = { ...data, pending: { limits: { daily_buy: 7_000_000 }, from: "2027-01-04" } };
    expect(wantedLimits(waiting).daily_buy).toBe(7_000_000);
    expect(changesOf(waiting, wantedLimits(waiting))).toEqual([]);
    expect(changesOf(waiting, limits)).toEqual([{ key: "daily_buy", to: 5_000_000, when: "now" }]);
    expect(changesOf(waiting, { ...limits, daily_buy: 6_000_000 })).toEqual([{ key: "daily_buy", to: 6_000_000, when: "later" }]);
  });

  it("단위에 맞게 적는다", () => {
    expect(limitText("daily_buy", 5_000_000)).toBe("5,000,000원");
    expect(limitText("stock_weight_pct", 12.5)).toBe("12.5%");
    expect(limitText("repeat_seconds", 30)).toBe("30초");
    expect(limitText("order_amount", null)).toBe("한도 없음");
  });
});

import { describe, expect, it } from "vitest";
import { at } from "@/lib/clock";
import type { TradeDot } from "@/chart/model";
import type { BacktestResult, CheckResult, StrategyOrder, Trade } from "@/lib/types";
import type { Checked } from "@/strategy/useCheck";
import { countFills, curveOf, dailyRows, dayMarks, dotsOf, elapsedLabel, elapsedPoints, fillsOf, lastDays, thin, tradeOfDot, worstTrade, type Fill } from "./curve";
import { daysBetween, EMPTY_FORM, formProblem, lastPeriod } from "./form";
import { tradeSentence } from "./StockCard";

const CASH = 1_000_000;
const DAY_1 = "2026-12-28";
const DAY_2 = "2026-12-29";
const trade = (no: number, pnl: number | null, more: Partial<Trade> = {}): Trade => ({
  no, code: "990010", shares: 10, buy_t: at(DAY_1, 10), buy_price: 1000, sell_t: at(DAY_2, 9, 30), sell_price: 1010, exit: "sell",
  pnl, pnl_pct: pnl === null ? null : pnl / 100, cost: 10, market_buy_pct: null, market_sell_pct: null, ...more,
});
const result = (rows: [number, number][], index: [number, number][] | null = null, orders: StrategyOrder[] = []): BacktestResult => ({
  equity: { columns: ["t", "value"], rows }, index: index && { columns: ["t", "change_pct"], rows: index }, trades: [], orders,
} as unknown as BacktestResult);
const order = (side: "buy" | "sell", filled_t: number | null, shares: number, price: number, trade_no: number | null = null): StrategyOrder => ({
  code: "990010", side, shares, filled_t, price: filled_t === null ? null : price, trade_no,
} as StrategyOrder);

/** 두 종목을 되는대로 나눠 사고 나눠 판다. 판 봉에서 다시 사기도 하고, 끝에는 팔지 않은 것이 남는다. */
function randomTrading(times: number): { fills: Fill[]; trades: Trade[] } {
  let seed = 7;
  const random = (below: number) => (seed = (seed * 48_271) % 2_147_483_647) % below;
  const orders: StrategyOrder[] = [];
  const trades: Trade[] = [];
  const held: Record<string, { shares: number; buy_t: number }> = { "990010": { shares: 0, buy_t: 0 }, "990020": { shares: 0, buy_t: 0 } };
  let t = at(DAY_1, 9);
  for (let turn = 0; turn < times; turn += 1) {
    t += random(3) * 60; // 0이면 같은 봉이다
    const code = random(2) ? "990010" : "990020";
    const now = held[code];
    if (now.shares === 0 || random(5) < 2) {
      if (now.shares === 0) now.buy_t = t;
      now.shares += 5;
      orders.push({ ...order("buy", t, 5, 1000), code });
    } else {
      const shares = Math.min(now.shares, 1 + random(8));
      now.shares -= shares;
      trades.push(trade(trades.length + 1, 0, { code, shares, buy_t: now.buy_t, sell_t: t }));
      orders.push({ ...order("sell", t, shares, 1010, trades.length), code });
    }
  }
  for (const [code, { shares, buy_t }] of Object.entries(held)) {
    if (shares > 0) trades.push(trade(trades.length + 1, 0, { code, shares, buy_t, sell_t: null, sell_price: null, exit: "open" }));
  }
  return { fills: fillsOf(orders), trades };
}

describe("자산 곡선", () => {
  it("시작 금액에 견준 수익률과 앞선 최고에서 내려온 만큼을 구한다", () => {
    const curve = curveOf(result([[at(DAY_1, 9, 5), 1_100_000], [at(DAY_1, 9, 10), 990_000], [at(DAY_1, 9, 15), 1_200_000]]), CASH);
    expect([...curve.bars.close.subarray(0, 3)].map((value) => Math.round(value * 100) / 100)).toEqual([10, -1, 20]);
    expect([...curve.drawdown].map((value) => Math.round(value * 100) / 100)).toEqual([0, -10, 0]);
    expect(curve.index).toBeNull();
  });

  it("첫 점부터 잃었으면 시작 금액에서 내려온 만큼이 낙폭이다", () => {
    expect(curveOf(result([[at(DAY_1, 9, 5), 950_000]]), CASH).drawdown[0]).toBeCloseTo(-5);
  });

  it("지수는 그때까지 나온 마지막 값을 쓰고, 아직 없으면 모름이다", () => {
    const curve = curveOf(result([[100, CASH], [200, CASH], [300, CASH]], [[150, 1], [300, 2]]), CASH);
    expect(curve.index?.[0]).toBeNaN();
    expect([...curve.index!.subarray(1)]).toEqual([1, 2]);
  });

  it("마지막 며칠의 점만 센다. 자정에 끝난 점은 앞날의 것이다", () => {
    const times = Float64Array.from([at("2026-12-23", 9), at("2026-12-24", 9), at("2026-12-24", 24), at(DAY_1, 9), at(DAY_1, 10)]);
    expect(lastDays(times, times.length, 1)).toBe(2);
    expect(lastDays(times, times.length, 2)).toBe(4);
    expect(lastDays(times, times.length, 9)).toBe(5);
  });

  it("날짜별 표는 그날의 마지막 평가액과 앞날에 견준 변화, 산 수와 판 수를 준다", () => {
    const rows = dailyRows(result([[at(DAY_1, 9, 5), 1_010_000], [at(DAY_1, 15, 30), 1_100_000], [at(DAY_2, 15, 30), 1_045_000]], [[at(DAY_1, 15, 30), 10], [at(DAY_2, 15, 30), 21]], [
      order("buy", at(DAY_1, 10), 5, 1000), order("buy", at(DAY_1, 11), 5, 1010), order("buy", null, 5, 1000), order("sell", at(DAY_2, 9, 30), 10, 1010, 1),
    ]), CASH);
    expect(rows.map((row) => [row.day, row.value, row.change, row.buys, row.sells])).toEqual([[DAY_1, 1_100_000, 100_000, 2, 0], [DAY_2, 1_045_000, -55_000, 0, 1]]);
    expect(rows[1].change_pct).toBeCloseTo(-5);
    expect(rows[1].return_pct).toBeCloseTo(4.5);
    expect(rows[1].index_pct).toBeCloseTo(10); // 21%는 첫날부터 쌓인 값이다
  });
});

describe("거래의 점", () => {
  const [T1, T2, T3, T4] = [at(DAY_1, 10), at(DAY_1, 11), at(DAY_1, 13), at(DAY_2, 9, 30)];
  const view = (dots: TradeDot[]) => dots.map((dot) => [tradeOfDot(dot.id), dot.side, dot.t, dot.picked]);

  it("나눠 사고 나눠 판 것은 거래의 수가 아니라 체결의 수로 센다", () => {
    // 10주를 두 번에 사서 두 번에 팔았다. 거래는 판 것 하나씩 둘이고, 처음 산 때가 같다.
    const orders = [order("buy", T1, 6, 1000), order("sell", T2, 3, 1005, 1), order("buy", T3, 4, 1020), order("sell", T4, 7, 1010, 2), order("buy", null, 1, 1000)];
    const trades = [trade(1, 5, { buy_t: T1, sell_t: T2, shares: 3 }), trade(2, -10, { buy_t: T1, sell_t: T4, shares: 7 })];
    const fills = fillsOf(orders);
    expect(countFills(fills)).toEqual({ buys: 2, sells: 2 });
    expect(view(dotsOf(fills, trades, 2, false, () => "가"))).toEqual([[2, "buy", T1, true], [1, "sell", T2, false], [2, "buy", T3, true], [2, "sell", T4, true]]);
    expect(view(dotsOf(fills, trades, 1, false, () => "가"))[0]).toEqual([1, "buy", T1, true]); // 처음 산 6주는 두 거래에 다 들었다
    expect(new Set(dotsOf(fills, trades, 1, false, () => "가").map((dot) => dot.id)).size).toBe(4);
  });

  it("끝까지 팔지 않은 거래는 산 점만 있고, 다 판 봉에서 다시 산 것은 새 거래의 것이다", () => {
    const orders = [order("buy", T1, 10, 1000), order("sell", T3, 10, 1010, 3), order("buy", T3, 10, 1010)];
    const trades = [trade(3, -10, { buy_t: T1, sell_t: T3 }), trade(4, 5, { buy_t: T3, sell_t: null, sell_price: null, exit: "open" })];
    const dots = dotsOf(fillsOf(orders), trades, 4, false, () => "가");
    expect(view(dots)).toEqual([[3, "buy", T1, false], [3, "sell", T3, false], [4, "buy", T3, true]]);
    expect(dots.map((dot) => dot.price)).toEqual([1000, 1010, 1010]);
    expect(dotsOf(fillsOf(orders), trades, null, true, () => "가나전자")[0]).toMatchObject({ price: null, title: "가나전자 1,000원에 10주 매수" });
  });

  it("나눠 사고 나눠 팔기를 되풀이해도 모든 거래를 훑어 찾은 것과 같다", () => {
    const { fills, trades } = randomTrading(400);
    const inside = (fill: Fill): Trade[] => {
      if (fill.side === "sell") return trades.filter((item) => item.no === fill.trade_no);
      const holding = trades.filter((item) => item.code === fill.code && item.buy_t <= fill.filled_t && (item.sell_t === null || item.sell_t >= fill.filled_t));
      const begun = holding.filter((item) => item.buy_t === fill.filled_t);
      return begun.length > 0 ? begun : holding;
    };
    expect(trades.length).toBeGreaterThan(150);
    for (const picked of [null, 1, 40, trades.length]) {
      const expected = fills.map((fill) => {
        const found = inside(fill);
        const isPicked = found.some((item) => item.no === picked);
        return [isPicked ? picked : found[0].no, fill.side, fill.filled_t, isPicked];
      });
      expect(view(dotsOf(fills, trades, picked, false, () => "가"))).toEqual(expected);
    }
  });

  it("수만 번 거래한 결과도 바로 그린다", () => {
    const { fills, trades } = randomTrading(100_000);
    const begin = performance.now();
    expect(dotsOf(fills, trades, 1, true, () => "가")).toHaveLength(fills.length);
    expect(performance.now() - begin).toBeLessThan(2_000); // 거래를 모두 훑으면 이것의 수십 배가 걸린다
  });

  it("처음에는 가장 크게 잃은 거래를 고르고, 잃은 것이 없으면 첫 거래를 고른다", () => {
    expect(worstTrade([trade(1, 100), trade(2, -300), trade(3, -20)])?.no).toBe(2);
    expect(worstTrade([trade(1, 100), trade(2, 50)])?.no).toBe(2);
    expect(worstTrade([trade(1, null)])?.no).toBe(1);
    expect(worstTrade([])).toBeNull();
  });

  it("거래를 한 문장으로 적는다", () => {
    expect(tradeSentence(trade(1, 1))).toBe("12-28 10:00 1,000원에 10주 사서 12-29 09:30 1,010원에 팔았어요");
    expect(tradeSentence(trade(1, 1, { exit: "stop_loss" }))).toContain("1,010원에 손절");
    expect(tradeSentence(trade(1, 1, { sell_t: null, sell_price: null, exit: "open" }))).toContain("끝까지 들고 있었어요");
  });
});

describe("다른 기간과 견주기", () => {
  it("밤을 빼고 며칠째인지로 맞춘다", () => {
    const points = elapsedPoints([[at(DAY_1, 8), CASH], [at(DAY_1, 20), CASH * 1.1], [at(DAY_2, 8, 1), CASH]], CASH);
    expect(points.map(([t]) => t)).toEqual([0, 43_200, 43_260]);
    expect(points[1][1]).toBeCloseTo(10);
    expect(points.map(([t]) => elapsedLabel(t))).toEqual(["1일째", "1일째", "2일째"]);
    expect(dayMarks(points, false).map((mark) => mark.text)).toEqual(["1일째", "2일째"]);
  });

  it("실제 날짜의 표시는 날이 바뀐 첫 점에만 둔다", () => {
    expect(dayMarks([[at(DAY_1, 9), 0], [at(DAY_1, 10), 0], [at(DAY_2, 9), 0]], true)).toEqual([{ t: at(DAY_1, 9), text: "12-28" }, { t: at(DAY_2, 9), text: "12-29" }]);
  });

  it("점을 줄여도 처음과 끝은 남는다", () => {
    const rows = Array.from({ length: 1000 }, (_, index) => index);
    const few = thin(rows, 10);
    expect([few.length, few[0], few.at(-1)]).toEqual([10, 0, 999]);
    expect(thin([1, 2], 10)).toEqual([1, 2]);
  });
});

describe("설정", () => {
  const days = ["2026-12-22", "2026-12-23", "2026-12-24", DAY_1, DAY_2];
  const checked = (check: unknown): Checked => ({ check: check as CheckResult | null, problem: null });
  const trading = checked({ ok: true, kind: "trade" });
  const form = { ...EMPTY_FORM, codes: ["990010"], from: DAY_1, to: DAY_2 };

  it("기간은 시세가 있는 거래일로 센다", () => {
    expect(lastPeriod(days, 2)).toEqual({ from: DAY_1, to: DAY_2 });
    expect(lastPeriod(days, 20)).toEqual({ from: days[0], to: DAY_2 });
    expect(lastPeriod([], 5)).toBeNull();
    expect(daysBetween(days, "2026-12-24", DAY_1)).toEqual(["2026-12-24", DAY_1]); // 25~27일은 쉬는 날이다
  });

  it("돌릴 수 없는 까닭을 문장으로 준다", () => {
    expect(formProblem(form, trading, days, "code")).toBeNull();
    expect(formProblem(form, trading, days, null)).toContain("전략을 골라");
    expect(formProblem(form, checked(null), days, "code")).toContain("검사하고 있어요");
    expect(formProblem(form, { check: null, problem: "코드를 검사하지 못했어요." }, days, "code")).toContain("검사하지 못했어요");
    expect(formProblem(form, checked({ ok: false }), days, "code")).toContain("틀린 곳");
    expect(formProblem(form, checked({ ok: true, kind: "chart" }), days, "code")).toContain("차트 전략");
    expect(formProblem({ ...form, codes: [] }, trading, days, "code")).toContain("종목");
    expect(formProblem({ ...form, from: "2026-12-25", to: "2026-12-26" }, trading, days, "code")).toContain("기간");
    expect(formProblem({ ...form, cash: 0 }, trading, days, "code")).toContain("시작 금액");
    expect(formProblem({ ...form, tax: null }, trading, days, "code")).toContain("없으면 0");
  });
});

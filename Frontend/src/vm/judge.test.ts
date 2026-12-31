import { describe, expect, it } from "vitest";
import { Bars } from "@/lib/bars";
import type { ChartFeed } from "@/lib/feed";
import type { BarRow, Evaluated } from "@/lib/types";
import type { EvaluateRequest, VmBars } from "./api";
import { Judge } from "./judge";

const row = (t: number): BarRow => [t, 100, 100, 100, 100, 1, 100, "regular", 100];
const feedWith = (code: string, times: number[]): ChartFeed => ({ code, interval: "1m", bars: Bars.from(times.map(row)) }) as unknown as ChartFeed;
const times = (sets: VmBars[]) => sets.map((set) => set.rows.map((item) => item[0]));

function setUp() {
  const calls: [method: string, ...rest: unknown[]][] = [];
  let sessions = 0;
  const answer = {} as Evaluated;
  const client = (name: string) => ({
    life: 1,
    call: async (method: string, args: unknown[]) => {
      if (method === "evaluate" || method === "open") {
        const request = args[0] as EvaluateRequest;
        calls.push([`${name}.${method}`, times(request.bars), request.position]);
      } else {
        calls.push([`${name}.${method}`, args[0], ...(args[1] ? [times(args[1] as VmBars[])] : [])]);
      }
      return method === "open" ? { session: ++sessions, result: answer } : answer;
    },
  });
  const live = client("live");
  const judge = new Judge(
    { source: "", check: { warmup_bars: 2, warmup_from_day_start: false }, feed: feedWith("990010", [60, 120, 180, 240, 300, 360]), leader: feedWith("990020", [60, 90, 180, 200, 300]), relations: null },
    { live, batch: client("batch") } as never,
  );
  return { calls, judge, live };
}
const go = new AbortController().signal;

describe("멈춘 봉의 조건", () => {
  it("앞쪽 봉과 보유를 함께 넣어 처음부터 구한다", async () => {
    const { calls, judge } = setUp();
    await judge.at(4, { shares: 10, average: 100 }, false, go);
    await judge.at(4, null, false, go);
    expect(calls).toEqual([
      ["batch.evaluate", [[180, 240, 300], [60, 90, 180, 200, 300]], { shares: 10, avg_entry_price: 100 }],
      ["batch.evaluate", [[180, 240, 300], [60, 90, 180, 200, 300]], { shares: 0, avg_entry_price: null }],
    ]);
  });

  it("재생할 때는 새로 끝난 봉만 이어 넣는다", async () => {
    const { calls, judge } = setUp();
    await judge.at(2, null, true, go);
    await judge.at(3, null, true, go);
    await judge.at(5, null, true, go);
    expect(calls.map((call) => call.slice(0, 3))).toEqual([
      ["live.open", [[60, 120, 180], [60, 90, 180]], { shares: 0, avg_entry_price: null }],
      ["live.push", 1, [[240], [200]]],
      ["live.push", 1, [[300, 360], [300]]],
    ]);
  });

  it("보유가 바뀌거나, 뒤로 가거나, VM이 새로 뜨면 다시 연다", async () => {
    const { calls, judge, live } = setUp();
    await judge.at(2, null, true, go);
    await judge.at(3, { shares: 1, average: 100 }, true, go);
    await judge.at(2, { shares: 1, average: 100 }, true, go);
    live.life = 2;
    await judge.at(3, { shares: 1, average: 100 }, true, go);
    expect(calls.map((call) => call[0])).toEqual(["live.open", "live.close", "live.open", "live.close", "live.open", "live.open"]);
  });

  it("멈추면 이어받던 계산을 닫고 새로 구한다", async () => {
    const { calls, judge } = setUp();
    await judge.at(2, null, true, go);
    await judge.at(3, null, false, go);
    expect(calls.map((call) => call[0])).toEqual(["live.open", "live.close", "batch.evaluate"]);
  });
});

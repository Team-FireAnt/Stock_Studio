import { beforeEach, describe, expect, it, vi } from "vitest";
import { Bars } from "@/lib/bars";
import { at } from "@/lib/clock";
import type { ChartFeed, FeedChange } from "@/lib/feed";
import type { BarRow, Evaluated } from "@/lib/types";
import type { EvaluateRequest, VmBars } from "./api";

// 진짜 VM 대신 무엇을 넣었는지 적는 것을 쓴다. plot의 값은 봉이 끝난 때 그대로라서 자리가 어긋나면 바로 드러난다.
const { calls, clock, vm } = vi.hoisted(() => {
  const calls: { name: string; times: number[]; leader: number[] }[] = [];
  const clock = { now: 0 };
  const evaluated = (bars: VmBars[]): Evaluated => ({
    ok: true, errors: [], markers: [], orders: [], hlines: [], conditions: [], position: null,
    plots: [{ name: "값", color: "", panel: "", unit: "", values: Float64Array.from(bars[0].rows, (row) => row[0]) }],
  }) as unknown as Evaluated;
  let sessions = 0;
  const client = (kind: string) => ({
    life: 1,
    call: async (method: string, args: unknown[]) => {
      const bars = method === "open" || method === "evaluate" ? (args[0] as EvaluateRequest).bars : (args[1] as VmBars[] | undefined);
      calls.push({ name: `${kind}.${method}`, times: (bars?.[0].rows ?? []).map((row) => row[0]), leader: (bars?.[1]?.rows ?? []).map((row) => row[0]) });
      if (!bars) return undefined;
      return method === "open" ? { session: (sessions += 1), result: evaluated(bars) } : evaluated(bars);
    },
  });
  return { calls, clock, vm: { live: client("live"), batch: client("batch") } };
});
vi.mock("./client", () => ({ liveVm: vm.live, batchVm: vm.batch, isCancelled: () => false }));
vi.mock("@/lib/clock", async (original) => ({ ...(await original<typeof import("@/lib/clock")>()), serverNow: () => clock.now }));

import { ChartRun, leaderSlice, warmupStart } from "./run";

const DAY_1 = "2026-12-28";
const DAY_2 = "2026-12-29";
const row = (t: number): BarRow => [t, 100, 110, 90, 105, 1, 100, "regular", 100];
const minutes = (day: string, count: number) => Array.from({ length: count }, (_, index) => at(day, 9, index + 1));

function feedOf(times: number[], code = "990010") {
  let told: (change: FeedChange) => void = () => {};
  const feed = {
    code, interval: "1m", more: false, bars: Bars.from(times.map(row)), loadOlder: vi.fn(async () => {}),
    subscribe: (listener: (change: FeedChange) => void) => {
      told = listener;
      return () => {};
    },
  };
  return { feed: feed as unknown as ChartFeed, loadOlder: feed.loadOlder, tell: (change: FeedChange) => told(change) };
}
const check = { warmup_bars: 3, warmup_from_day_start: false, requirements: {} } as never;
const settle = (wait = 0) => new Promise((resolve) => setTimeout(resolve, wait));

describe("앞쪽에 넣을 봉", () => {
  it("필요한 만큼만 앞에서 시작하고, 모자라면 맨 앞이다", () => {
    const bars = Bars.from(minutes(DAY_1, 20).map(row));
    expect(warmupStart(bars, 10, { warmup_bars: 3, warmup_from_day_start: false })).toBe(7);
    expect(warmupStart(bars, 2, { warmup_bars: 3, warmup_from_day_start: false })).toBe(0);
  });
  it("하루마다 새로 시작하는 값을 쓰면 그날의 첫 봉부터 넣는다", () => {
    const bars = Bars.from([...minutes(DAY_1, 20), ...minutes(DAY_2, 20)].map(row));
    expect(warmupStart(bars, 32, { warmup_bars: 3, warmup_from_day_start: true })).toBe(20);
    expect(warmupStart(bars, 21, { warmup_bars: 3, warmup_from_day_start: true })).toBe(0);
  });
  it("기준 종목도 같은 수만큼 앞에서 시작하고, 계산할 봉보다 뒤의 것은 넣지 않는다", () => {
    const leader = Bars.from([60, 120, 180, 240, 300, 360].map(row));
    expect(leaderSlice(leader, 240, 300, 2)).toEqual([1, 5]);
    expect(leaderSlice(leader, 60, 90, 2)).toEqual([0, 1]);
  });
});

describe("차트의 계산", () => {
  beforeEach(() => {
    calls.length = 0;
  });
  const start = (times: number[], leader?: number[]) => {
    const main = feedOf(times);
    const other = leader ? feedOf(leader, "990020") : null;
    const changed = vi.fn();
    const run = new ChartRun({ source: "", check, feed: main.feed, leader: other?.feed ?? null }, changed);
    return { ...main, run, changed, other };
  };
  /** 값이 제 봉의 자리에 있는지. 봉이 끝난 때를 그대로 돌려주게 해서 견줄 수 있다. */
  const isAligned = (run: ChartRun, bars: Bars) => [...run.output!.plots[0].values].every((value, index) => value === bars.t[run.output!.start - bars.base + index]);

  it("끝난 봉까지만 이어받을 수 있게 계산하고, 만들어지는 봉은 따로 구한다", async () => {
    const times = minutes(DAY_1, 30);
    clock.now = times[29] - 20;
    const { run, feed } = start(times);
    run.show(20, 30);
    await settle(5);
    expect(calls.map((call) => [call.name, call.times.length])).toEqual([["live.open", 29], ["live.peek", 1]]);
    expect(calls[1].times).toEqual([times[29]]);
    expect(run.output!.plots[0].values).toHaveLength(30);
    expect(isAligned(run, feed.bars)).toBe(true);
    run.destroy();
  });

  it("틱이 오면 만들어지는 봉만, 봉이 바뀌면 끝난 봉을 한 번만 이어 넣는다", async () => {
    const times = minutes(DAY_1, 30);
    clock.now = times[29] - 20;
    const { run, feed, tell } = start(times);
    run.show(20, 30);
    await settle(5);
    calls.length = 0;
    tell("last");
    await settle();
    expect(calls.map((call) => call.name)).toEqual(["live.peek"]);

    calls.length = 0;
    clock.now = times[29] + 5;
    feed.bars.append(row(times[29] + 60));
    tell("append");
    await settle();
    expect(calls.map((call) => [call.name, call.times])).toEqual([["live.push", [times[29]]], ["live.peek", [times[29] + 60]]]);
    expect(run.output!.plots[0].values).toHaveLength(31);
    expect(isAligned(run, feed.bars)).toBe(true);
    run.destroy();
  });

  it("이미 계산한 구간 안에서 움직이면 다시 계산하지 않는다", async () => {
    const times = minutes(DAY_1, 30);
    clock.now = times[29] + 600;
    const { run } = start(times);
    run.show(20, 30);
    await settle(5);
    const before = calls.length;
    run.show(10, 25);
    await settle(5);
    expect(calls).toHaveLength(before);
    run.destroy();
  });

  it("준비용으로 넣은 봉이 보일 만큼 왼쪽으로 가면 다시 계산한다", async () => {
    // 준비용 봉의 지표는 비었거나 모자란 값이라 그대로 보여 주면 안 된다(FE-VM-13).
    const times = [...minutes(DAY_1, 300), ...minutes(DAY_2, 300)];
    clock.now = times[599] + 600;
    const { run } = start(times);
    run.show(580, 600);
    await settle(5);
    expect(run.output!.start).toBe(580 - 240 - 3); // 앞에 240봉을 더 계산하고, 그 앞에 준비용 봉 셋을 넣는다
    const before = calls.length;
    run.show(340, 360);
    await settle(5);
    expect(calls).toHaveLength(before);
    run.show(339, 359);
    await settle(5);
    expect(calls.length).toBeGreaterThan(before);
    expect(run.output!.start).toBe(339 - 240 - 3);
    run.show(0, 20); // 맨 앞의 봉은 준비할 봉이 없다. 있는 것으로 계산하고 되풀이하지 않는다
    await settle(5);
    const last = calls.length;
    run.show(0, 21);
    await settle(5);
    expect(calls).toHaveLength(last);
    run.destroy();
  });

  it("옛 봉이 앞에 붙어도 값이 제자리에 있다", async () => {
    const times = [...minutes(DAY_1, 30), ...minutes(DAY_2, 30)];
    clock.now = times[59] + 600;
    const { run, feed, tell } = start(times.slice(30));
    run.show(0, 30);
    await settle(5);
    feed.bars.prepend(times.slice(0, 30).map(row));
    tell("older");
    run.show(0, 60);
    await settle(5);
    expect(run.output!.start).toBe(-30);
    expect(isAligned(run, feed.bars)).toBe(true);
    run.destroy();
  });

  it("앞쪽 봉이 모자라면 더 읽어 달라고 한다", async () => {
    const { run, feed, loadOlder } = start(minutes(DAY_1, 30));
    (feed as { more: boolean }).more = true;
    clock.now = feed.bars.t[29] + 600;
    run.show(0, 10);
    await settle(5);
    expect(loadOlder).toHaveBeenCalledTimes(1);
    run.destroy();
  });

  it("기준 종목이 있으면 봉이 바뀔 때 이어 넣지 않고 새로 계산한다", async () => {
    const times = minutes(DAY_1, 30);
    clock.now = times[29] - 20;
    const { run, feed, other, tell } = start(times, times.slice(0, 29));
    run.show(20, 30);
    await settle(5);
    expect(calls[0].leader).toEqual(times.slice(0, 29));
    calls.length = 0;
    clock.now = times[29] + 5;
    feed.bars.append(row(times[29] + 60));
    other!.feed.bars.append(row(times[29]));
    tell("append");
    await settle(5);
    expect(calls.filter((call) => call.name === "live.push")).toEqual([]);
    await settle(330);
    const opened = calls.find((call) => call.name === "live.open");
    expect(opened?.times.at(-1)).toBe(times[29]);
    expect(opened?.leader.at(-1)).toBe(times[29]);
    run.destroy();
  });
});

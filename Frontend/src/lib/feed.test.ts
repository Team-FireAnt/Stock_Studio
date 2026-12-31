import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { TickMessage } from "./market-socket";
import type { BarRow, TickRow } from "./types";

const wires = vi.hoisted(() => ({
  get: vi.fn(),
  ticks: null as ((message: TickMessage) => void) | null,
  minute: null as ((bars: { rows: BarRow[]; cum: number | null }) => void) | null,
}));
vi.mock("./api", () => ({ api: { get: wires.get }, withParams: (path: string) => path, reasonOf: String }));
vi.mock("./market-socket", () => ({
  marketSocket: {
    watchTicks: (_code: string, listener: (message: TickMessage) => void) => { wires.ticks = listener; return () => { wires.ticks = null; }; },
    onMinuteBars: (_code: string, listener: (bars: { rows: BarRow[]; cum: number | null }) => void) => { wires.minute = listener; return () => { wires.minute = null; }; },
    onReconnect: () => () => {},
    indices: { get: () => [], subscribe: () => () => {} },
  },
}));

const { at } = await import("./clock");
const { BarFeed } = await import("./feed");

const DAY = "2026-12-30";
const NEXT = "2027-01-04";
const minute = (hour: number, min: number, price: number, volume: number): BarRow => [at(DAY, hour, min), price, price, price, price, volume, price * volume, "regular", 990];
const day = (date: string, price: number, volume: number): BarRow => [at(date, 20), price, price, price, price, volume, price * volume, "regular", 990];
let cum = 0;
/** 누적 거래량을 이어 가는 체결 하나. */
const tick = (t: number, price: number, volume: number): TickRow => {
  cum += volume;
  return ["990010", t, price, volume, cum, "buy", "KRX"];
};
const lastBar = (feed: InstanceType<typeof BarFeed>) => feed.bars.row(feed.bars.length - 1);
const settle = () => vi.advanceTimersByTimeAsync(0);

beforeEach(() => {
  vi.useFakeTimers({ now: (at(DAY, 9, 31) + 10) * 1000 });
  wires.get.mockReset();
  cum = 300;
});
afterEach(() => vi.useRealTimers());

describe("만들어지는 봉", () => {
  const open = async (interval: "1m" | "5m" = "1m") => {
    wires.get.mockResolvedValue({ rows: [minute(9, 30, 1_000, 100), minute(9, 31, 1_000, 200)], more: false, cum_volume: 300 });
    const feed = new BarFeed("990010", interval, true);
    const changes: string[] = [];
    const stop = feed.subscribe((change) => changes.push(change));
    await settle();
    return { feed, changes, stop };
  };

  it("틱으로 마지막 봉을 키우고, 1분이 바뀌면 새 봉을 붙인다", async () => {
    const { feed, changes } = await open();
    expect(feed.bars.length).toBe(2);
    wires.ticks!({ kind: "ticks", rows: [tick(at(DAY, 9, 31) + 11, 1_010, 5), tick(at(DAY, 9, 31) + 12, 990, 7)] } as TickMessage);
    expect(feed.bars.length).toBe(3);
    expect(lastBar(feed)).toEqual([at(DAY, 9, 32), 1_010, 1_010, 990, 990, 12, 1_010 * 5 + 990 * 7, "regular", 990]);
    wires.ticks!({ kind: "ticks", rows: [tick(at(DAY, 9, 32), 1_020, 3)] } as TickMessage);
    expect(feed.bars.length).toBe(4);
    expect(changes).toEqual(["reset", "append", "append"]);
  });

  it("이미 반영한 체결은 다시 더하지 않는다", async () => {
    const { feed } = await open();
    const row = tick(at(DAY, 9, 31) + 11, 1_010, 5);
    wires.ticks!({ kind: "ticks", rows: [row] } as TickMessage);
    wires.ticks!({ kind: "ticks", rows: [row] } as TickMessage);
    expect(lastBar(feed)[5]).toBe(5);
  });

  it("서버가 확정한 봉이 오면 그 값으로 고친다", async () => {
    const { feed, changes } = await open();
    wires.ticks!({ kind: "ticks", rows: [tick(at(DAY, 9, 31) + 11, 1_010, 5)] } as TickMessage);
    wires.minute!({ rows: [[at(DAY, 9, 32), 1_010, 1_030, 1_000, 1_005, 9, 9_090, "regular", 990]], cum: 309 });
    expect(feed.bars.length).toBe(3);
    expect(lastBar(feed)[2]).toBe(1_030);
    expect(changes.at(-1)).toBe("correct");
  });

  it("읽는 동안 온 체결은 읽은 봉 위에 한 번만 더한다", async () => {
    let answer: (value: unknown) => void = () => {};
    wires.get.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    const feed = new BarFeed("990010", "1m", true);
    feed.subscribe(() => {});
    wires.ticks!({ kind: "ticks", rows: [tick(at(DAY, 9, 31) + 5, 1_000, 10), tick(at(DAY, 9, 31) + 6, 1_050, 20)] } as TickMessage);
    // 서버의 봉은 앞의 체결(누적 310)까지 반영했다.
    answer({ rows: [minute(9, 31, 1_000, 300), [at(DAY, 9, 32), 1_000, 1_000, 1_000, 1_000, 10, 10_000, "regular", 990]], more: false, cum_volume: 310 });
    await settle();
    expect(lastBar(feed)).toEqual([at(DAY, 9, 32), 1_000, 1_050, 1_000, 1_050, 30, 10_000 + 1_050 * 20, "regular", 990]);
  });

  it("오늘 첫 체결 전에 연 일봉도 첫 체결부터 움직인다", async () => {
    // 어제까지의 봉만 있으면 서버는 오늘의 누적 거래량을 0으로 준다.
    wires.get.mockResolvedValue({ rows: [day("2026-12-29", 1_000, 90_000)], more: false, cum_volume: 0 });
    const feed = new BarFeed("990010", "1d", true);
    feed.subscribe(() => {});
    await settle();
    cum = 0;
    wires.ticks!({ kind: "ticks", rows: [tick(at(DAY, 9, 31) + 11, 1_010, 5)] } as TickMessage);
    expect(feed.bars.length).toBe(2);
    expect(lastBar(feed)).toEqual([at(DAY, 20), 1_010, 1_010, 1_010, 1_010, 5, 5_050, "regular", 1_000]);
  });

  it("날이 바뀌면 어제 체결은 버리고 오늘 체결만 더한다", async () => {
    const { feed } = await open();
    const old = tick(at(DAY, 9, 31) + 11, 1_010, 5_000); // 어제 누적은 5,300이다
    wires.ticks!({ kind: "ticks", rows: [old] } as TickMessage);
    vi.setSystemTime(at(NEXT, 9, 0) * 1000 + 5_000);
    wires.get.mockResolvedValue({ rows: [day(DAY, 1_010, 5_300)], more: false, cum_volume: 0 });
    await feed.reload();
    cum = 0;
    wires.ticks!({ kind: "ticks", rows: [tick(at(NEXT, 9, 0) + 1, 1_100, 7)] } as TickMessage);
    wires.ticks!({ kind: "ticks", rows: [old] } as TickMessage); // 늦게 다시 온 어제 체결
    wires.ticks!({ kind: "ticks", rows: [tick(at(NEXT, 9, 0) + 2, 1_120, 3)] } as TickMessage);
    expect(feed.bars.length).toBe(2);
    expect(lastBar(feed).slice(0, 6)).toEqual([at(NEXT, 9, 1), 1_100, 1_120, 1_100, 1_120, 10]);
    const asked = wires.get.mock.calls.length;
    await vi.advanceTimersByTimeAsync(3_000);
    expect(wires.get).toHaveBeenCalledTimes(asked); // 빠진 체결이 있다고 잘못 알고 되풀이해 묻지 않는다
  });

  it("보는 사람이 없으면 틱을 더 받지 않는다", async () => {
    const { stop } = await open();
    stop();
    expect(wires.ticks).toBeNull();
    expect(wires.minute).toBeNull();
  });
});

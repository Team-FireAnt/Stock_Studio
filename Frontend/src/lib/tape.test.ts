import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { TickRow } from "./types";

const socket = vi.hoisted(() => ({ listener: null as null | ((message: unknown) => void), stopped: 0 }));
const get = vi.hoisted(() => vi.fn());
vi.mock("./market-socket", () => ({
  marketSocket: {
    watchTicks: (_: string, listener: (message: unknown) => void) => {
      socket.listener = listener;
      return () => { socket.stopped += 1; };
    },
  },
}));
vi.mock("./api", () => ({ api: { get } }));

const { hasGap, insertTicks, Tape } = await import("./tape");
const tick = (cum: number, volume = 10, t = 1_798_592_400): TickRow => ["990010", t, 71_000, volume, cum, "buy", "KRX"];
const flush = () => vi.advanceTimersByTimeAsync(0);

describe("틱 모음", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    get.mockReset().mockResolvedValue({ rows: [tick(80), tick(90), tick(100)], more: true });
    socket.stopped = 0;
  });
  afterEach(() => vi.useRealTimers());

  it("누적 거래량으로 빠진 틱을 알아본다", () => {
    expect(hasGap(100, tick(110))).toBe(false);
    expect(hasGap(100, tick(130))).toBe(true);
  });
  it("끼워 넣을 때 이미 있는 것은 버린다", () => {
    const rows = [tick(100), tick(130)];
    expect(insertTicks(rows, [tick(110), tick(100), tick(120)])).toBe(2);
    expect(rows.map((row) => row[4])).toEqual([100, 110, 120, 130]);
  });

  it("서버가 첫 묶음을 주지 않아도 물어봐서 채운다", async () => {
    const tape = new Tape("990010");
    const changes: string[] = [];
    tape.subscribe((change) => changes.push(change.kind));
    expect(tape.ready).toBe(false);
    await flush();
    expect(tape.ready).toBe(true);
    expect(tape.rows.map((row) => row[4])).toEqual([80, 90, 100]);
    socket.listener!({ kind: "ticks", rows: [tick(110), tick(110)] });
    expect(tape.rows.at(-1)![4]).toBe(110);
    expect(tape.rows).toHaveLength(4);
    expect(changes).toEqual(["reset", "append"]);
  });

  it("빠진 구간은 다시 물어 메운다", async () => {
    const tape = new Tape("990010");
    tape.subscribe(() => {});
    await flush();
    get.mockResolvedValue({ rows: [tick(110), tick(120)], more: false });
    socket.listener!({ kind: "ticks", rows: [tick(130)] });
    expect(tape.rows.map((row) => row[4])).toEqual([80, 90, 100, 130]);
    await vi.advanceTimersByTimeAsync(1300);
    expect(get).toHaveBeenLastCalledWith("/api/ticks", { code: "990010", from_cum: 100, to_cum: 120 });
    expect(tape.rows.map((row) => row[4])).toEqual([80, 90, 100, 110, 120, 130]);
  });

  it("다음 날 첫 체결이 오면 어제 체결을 비우고 새로 센다", async () => {
    const tape = new Tape("990010");
    const changes: string[] = [];
    tape.subscribe((change) => changes.push(change.kind));
    await flush();
    const morning = 1_798_592_400 + 5 * 86_400;
    // 첫 체결의 수량이 어제 누적보다 많아도 다음 날 것이다.
    socket.listener!({ kind: "ticks", rows: [tick(500, 500, morning), tick(510, 10, morning + 1)] });
    expect(tape.rows.map((row) => row[4])).toEqual([500, 510]);
    expect(changes).toEqual(["reset", "reset", "append"]);
    await vi.advanceTimersByTimeAsync(2_000);
    expect(get).toHaveBeenCalledTimes(1); // 어제와 오늘 사이를 빠진 구간으로 여기지 않는다
  });

  it("다음 날의 첫 묶음은 어제 체결에 잇지 않는다", async () => {
    const tape = new Tape("990010");
    tape.subscribe(() => {});
    await flush();
    const morning = 1_798_592_400 + 5 * 86_400;
    socket.listener!({ kind: "snapshot", rows: [tick(95, 95, morning), tick(120, 25, morning + 1)] });
    expect(tape.rows.map((row) => row[4])).toEqual([95, 120]);
  });

  it("잠깐 닫았다 열면 받은 것을 그대로 쓴다", async () => {
    const tape = new Tape("990010");
    tape.subscribe(() => {})();
    await flush();
    tape.subscribe(() => {});
    await vi.advanceTimersByTimeAsync(10_000);
    expect(get).toHaveBeenCalledTimes(1);
    expect(tape.rows).toHaveLength(3);
    expect(socket.stopped).toBe(0);
  });

  it("오래 닫혀 있으면 비우고, 늦게 온 답은 버린다", async () => {
    let answer: (value: unknown) => void = () => {};
    get.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    const tape = new Tape("990010");
    tape.subscribe(() => {})();
    await vi.advanceTimersByTimeAsync(6_000);
    expect(socket.stopped).toBe(1);
    answer({ rows: [tick(80)], more: true });
    await flush();
    expect(tape.rows).toHaveLength(0);
    expect(tape.ready).toBe(false);
  });
});

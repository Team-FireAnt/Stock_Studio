import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeSocket } from "./fake-socket";
import type { MarketState } from "./types";

const state = { t: 1_798_592_400, session: "regular" } as MarketState;
const { latest } = FakeSocket;

describe("시세 연결", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.resetModules();
    FakeSocket.all = [];
    vi.stubGlobal("WebSocket", FakeSocket);
    vi.stubGlobal("location", { protocol: "http:", host: "localhost" });
    vi.spyOn(console, "warn").mockImplementation(() => {});
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("끊겼다 이어지면 놓친 값을 다시 읽게 한다", async () => {
    const { marketSocket } = await import("./market-socket");
    const again = vi.fn();
    marketSocket.onReconnect(again);
    marketSocket.start();
    latest().open();
    latest().say({ type: "hello", state });
    expect(marketSocket.link.get()).toBe("open");
    expect(again).not.toHaveBeenCalled();
    latest().end(1006);
    expect(marketSocket.link.get()).toBe("lost");
    vi.advanceTimersByTime(300);
    latest().open();
    latest().say({ type: "hello", state });
    expect(again).toHaveBeenCalledOnce();
  });

  it("창이 너무 많아 받아 주지 않으면 까닭을 남기고 30초 뒤에 다시 해 본다", async () => {
    const { marketSocket } = await import("./market-socket");
    const again = vi.fn();
    marketSocket.onReconnect(again);
    marketSocket.start();
    latest().open();
    latest().say({ type: "hello", state });
    latest().end(1006);
    vi.advanceTimersByTime(300);
    for (let round = 0; round < 3; round += 1) {
      latest().open();
      latest().say({ type: "error", message: "쓰지 않는 창을 닫아 주세요." });
      latest().end(4429);
      expect(marketSocket.link.get()).toBe("refused");
      expect(marketSocket.refusal).toBe("쓰지 않는 창을 닫아 주세요.");
      const count = FakeSocket.all.length;
      vi.advanceTimersByTime(29_000);
      expect(FakeSocket.all).toHaveLength(count);
      vi.advanceTimersByTime(1_000);
      expect(FakeSocket.all).toHaveLength(count + 1);
    }
    expect(again).not.toHaveBeenCalled(); // 이어진 적이 없으니 서버에 다시 묻지 않는다
  });
});

describe("지수 합치기", () => {
  it("실시간 값에 하루의 선과 종목 수를 더하고, 읽는 사이에 온 더 새로운 값은 남긴다", async () => {
    const { mergeIndices } = await import("./market-socket");
    const live = [{ name: "KOSPI", value: 101, change_pct: 1, t: 20 }];
    const read = { name: "KOSPI", value: 100, change_pct: 0, t: 10, up: 3, spark: [[10, 100]] as [number, number][] };
    expect(mergeIndices(live, [read])).toEqual([{ ...read, value: 101, change_pct: 1, t: 20 }]);
    expect(mergeIndices([read], [{ name: "KOSPI", value: 102, change_pct: 2, t: 30 }])).toEqual([{ ...read, value: 102, change_pct: 2, t: 30 }]);
    expect(mergeIndices([], [read])).toEqual([read]);
  });
  it("값이 새로 와도 전일 대비가 함께 움직여서 전일 종가의 자리가 그대로다", async () => {
    const { mergeIndices } = await import("./market-socket");
    const read = { name: "KOSPI", value: 100, change_pct: 25, change: 20, t: 10 };
    const [later] = mergeIndices([read], [{ name: "KOSPI", value: 104, change_pct: 30, t: 20 }]);
    expect(later).toMatchObject({ value: 104, change: 24 });
    expect(mergeIndices([later], [read])[0]).toMatchObject({ value: 104, change_pct: 30, change: 24, t: 20 });
  });
});

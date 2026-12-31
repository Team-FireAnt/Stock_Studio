// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Strategy } from "@/lib/types";

const put = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { put, get: vi.fn(), post: vi.fn(), delete: vi.fn() } }));

const { ApiError } = await import("@/lib/api");
const { readDraft, StrategyFile } = await import("./StrategyFile");
const strategy = (patch: Partial<Strategy> = {}): Strategy => ({ id: 7, name: "내 전략", source: "처음", created: 1, updated: 10, ...patch });
const later = (time: number) => vi.advanceTimersByTimeAsync(time);

describe("전략 저장", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    localStorage.clear();
    put.mockReset().mockImplementation(async (_: string, body: { source?: string; name?: string; base_updated: number }) =>
      strategy({ source: body.source ?? "처음", name: body.name ?? "내 전략", updated: body.base_updated + 1 }));
  });
  afterEach(() => vi.useRealTimers());

  it("고치면 초안을 남기고 1초 뒤 한 번만 저장한다", async () => {
    const file = new StrategyFile(strategy());
    file.edit("하나");
    await later(600);
    file.edit("둘");
    expect(readDraft(7)).toEqual({ source: "둘", base: 10 });
    await later(900);
    expect(put).not.toHaveBeenCalled();
    await later(200);
    expect(put).toHaveBeenCalledExactlyOnceWith("/api/strategies/7", { source: "둘", base_updated: 10 });
    expect(file.state.get().save).toBe("saved");
    expect(readDraft(7)).toBeNull();
  });

  it("저장하는 사이에 고친 것은 이어서 저장한다", async () => {
    let finish: (value: Strategy) => void = () => {};
    put.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const file = new StrategyFile(strategy());
    file.edit("하나");
    await later(1000);
    file.edit("둘");
    finish(strategy({ source: "하나", updated: 11 }));
    await later(0);
    expect(readDraft(7)).toEqual({ source: "둘", base: 11 });
    await later(1000);
    expect(put).toHaveBeenLastCalledWith("/api/strategies/7", { source: "둘", base_updated: 11 });
  });

  it("읽어 둔 것을 먼저 열어도, 뒤에 온 서버의 것이 더 새로우면 바꾼다", () => {
    const file = new StrategyFile(strategy());
    const replaced = vi.fn();
    file.onReplace = replaced;
    file.receive(strategy());
    expect(replaced).not.toHaveBeenCalled();
    file.receive(strategy({ source: "저쪽에서 고친 것", updated: 20 }));
    expect(replaced).toHaveBeenCalledExactlyOnceWith("저쪽에서 고친 것");
    expect(file.state.get()).toMatchObject({ save: "saved", theirs: null });
  });

  it("창을 닫았다 열면 초안에서 이어서 쓴다", async () => {
    new StrategyFile(strategy()).edit("쓰던 것");
    const again = new StrategyFile(strategy());
    expect(again.start).toBe("쓰던 것");
    await later(1000);
    expect(put).toHaveBeenCalledWith("/api/strategies/7", { source: "쓰던 것", base_updated: 10 });
  });

  it("다른 곳에서 고쳤으면 묻고, 내 것을 남기면 그 위에 저장한다", async () => {
    const theirs = strategy({ source: "저쪽", updated: 20 });
    put.mockRejectedValueOnce(new ApiError(409, "conflict", "다른 곳에서 고쳤어요.", { current: theirs }));
    const file = new StrategyFile(strategy());
    file.edit("이쪽");
    await later(1000);
    expect(file.state.get()).toMatchObject({ save: "conflict", theirs });
    file.edit("이쪽 더");
    await later(5000);
    expect(put).toHaveBeenCalledTimes(1);
    file.resolve("mine");
    await later(0);
    expect(put).toHaveBeenLastCalledWith("/api/strategies/7", { source: "이쪽 더", base_updated: 20 });
    expect(file.state.get().save).toBe("saved");
  });

  it("저쪽 것을 고르면 편집기에 알린다", async () => {
    put.mockRejectedValueOnce(new ApiError(409, "conflict", "다른 곳에서 고쳤어요.", { current: strategy({ source: "저쪽", updated: 20 }) }));
    const file = new StrategyFile(strategy());
    file.onReplace = vi.fn();
    file.edit("이쪽");
    await later(1000);
    file.resolve("theirs");
    expect(file.onReplace).toHaveBeenCalledWith("저쪽");
    expect(file.unsaved).toBe(false);
    expect(readDraft(7)).toBeNull();
  });

  it("낡은 초안이 남아 있으면 열 때 묻는다", () => {
    localStorage.setItem("ss:draft:7", JSON.stringify({ source: "옛 초안", base: 5 }));
    const file = new StrategyFile(strategy());
    expect(file.state.get().save).toBe("conflict");
    expect(file.start).toBe("옛 초안");
  });

  it("서버가 받지 못하면 까닭을 남기고, 다시 누르면 저장한다", async () => {
    put.mockRejectedValueOnce(new ApiError(503, "http_503", "서버가 쉬고 있어요."));
    const file = new StrategyFile(strategy());
    file.rename("새 이름");
    await later(0);
    expect(file.state.get()).toMatchObject({ save: "failed", problem: "서버가 쉬고 있어요." });
    file.retry();
    await later(0);
    expect(put).toHaveBeenLastCalledWith("/api/strategies/7", { name: "새 이름", base_updated: 10 });
    expect(await file.flush()).toMatchObject({ name: "새 이름", updated: 11 });
  });
});

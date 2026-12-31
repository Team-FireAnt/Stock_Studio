// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { forget, invalidate, setQueryData, useQuery, type Query } from "./query";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root;
let seen: Query<number>;
let count = 0;
const settle = () => act(async () => void (await new Promise((resolve) => setTimeout(resolve, 5))));

function Reader({ name, fetcher }: { name: string; fetcher: () => Promise<number> }) {
  seen = useQuery(name, fetcher);
  return null;
}

describe("useQuery", () => {
  beforeEach(() => {
    root = createRoot(document.createElement("div"));
    count = 0;
  });
  afterEach(() => act(() => root.unmount()));

  const show = (name: string, fetcher: () => Promise<number>) => act(async () => root.render(<Reader name={name} fetcher={fetcher} />));

  it("값을 읽고, 무효로 하면 보고 있는 화면이 바로 다시 읽는다", async () => {
    await show("a", async () => (count += 1));
    await settle();
    expect(seen.data).toBe(1);
    await act(async () => invalidate((key) => key === "a"));
    await settle();
    expect(seen.data).toBe(2);
  });

  it("다시 읽기에 실패해도 마지막 값을 그대로 둔다", async () => {
    let broken = false;
    await show("b", async () => {
      if (broken) throw new Error("끊김");
      return 7;
    });
    await settle();
    broken = true;
    await act(async () => invalidate((key) => key === "b"));
    await settle();
    expect(seen.data).toBe(7);
    expect((seen.error as Error).message).toBe("끊김");
  });

  it("잊으면 값을 지우고, 읽던 것이 뒤늦게 와도 쓰지 않는다", async () => {
    let release: (value: number) => void = () => {};
    const fetcher = vi.fn<() => Promise<number>>().mockImplementationOnce(() => new Promise((resolve) => (release = resolve))).mockResolvedValue(20);
    await show("c", fetcher);
    await act(async () => forget((key) => key === "c"));
    release(10);
    await settle();
    expect(seen.data).toBe(20);
    expect(fetcher).toHaveBeenCalledTimes(2);
  });

  it("서버가 밀어 준 값을 바로 보여 준다", async () => {
    await show("d", async () => 1);
    await settle();
    await act(async () => setQueryData<number>("d", (now) => (now ?? 0) + 41));
    expect(seen.data).toBe(42);
  });
});

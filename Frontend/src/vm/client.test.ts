import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { VmAnswer, VmCall } from "./api";
import { Cancelled, VmClient } from "./client";

class FakeWorker {
  static made: FakeWorker[] = [];
  calls: VmCall[] = [];
  terminated = false;
  onmessage: ((event: { data: VmAnswer }) => void) | null = null;
  onerror: ((event: { preventDefault?: () => void }) => void) | null = null;
  constructor() {
    FakeWorker.made.push(this);
  }
  postMessage(call: VmCall): void {
    this.calls.push(call);
  }
  terminate(): void {
    this.terminated = true;
  }
  answer(result: unknown): void {
    this.onmessage?.({ data: { id: this.calls.at(-1)!.id, ok: true, result } });
  }
}

const make = () => new VmClient(() => new FakeWorker() as unknown as Worker);

describe("VmClient", () => {
  beforeEach(() => {
    FakeWorker.made = [];
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("한 번에 하나씩 차례대로 맡긴다", async () => {
    const client = make();
    const first = client.call("check", ["a"]);
    const second = client.call("check", ["b"]);
    const [worker] = FakeWorker.made;
    expect(worker.calls).toHaveLength(1);
    worker.answer("A");
    await expect(first).resolves.toBe("A");
    expect(worker.calls[1].args).toEqual(["b"]);
    worker.answer("B");
    await expect(second).resolves.toBe("B");
  });

  it("줄에 있던 일을 그만두면 Worker에 보내지 않는다", async () => {
    const client = make();
    const controller = new AbortController();
    const first = client.call("check", ["a"]);
    const second = client.call("check", ["b"], controller.signal);
    const refused = expect(second).rejects.toBeInstanceOf(Cancelled);
    controller.abort();
    await refused;
    FakeWorker.made[0].answer("A");
    await first;
    expect(FakeWorker.made[0].calls).toHaveLength(1);
  });

  it("돌고 있는 일을 그만두면 Worker를 끝내고 다음 일을 새 Worker로 한다", async () => {
    const client = make();
    const controller = new AbortController();
    const long = client.call("evaluate", [{ source: "", code: "", bars: [] }], controller.signal);
    const refused = expect(long).rejects.toBeInstanceOf(Cancelled);
    const next = client.call("check", ["b"]);
    controller.abort();
    await refused;
    expect(FakeWorker.made[0].terminated).toBe(false);
    vi.advanceTimersByTime(200);
    expect(FakeWorker.made[0].terminated).toBe(true);
    expect(client.life).toBe(2);
    FakeWorker.made[1].answer("B");
    await expect(next).resolves.toBe("B");
  });

  it("그만둔 일이 곧 끝나면 Worker를 그대로 쓴다", async () => {
    const client = make();
    const controller = new AbortController();
    const long = client.call("check", ["a"], controller.signal);
    const refused = expect(long).rejects.toBeInstanceOf(Cancelled);
    controller.abort();
    FakeWorker.made[0].answer("A");
    await refused;
    vi.advanceTimersByTime(500);
    expect(FakeWorker.made[0].terminated).toBe(false);
    expect(client.life).toBe(1);
  });
});

import { beforeEach, describe, expect, it, vi } from "vitest";
import type { CheckResult, Strategy } from "@/lib/types";

const checkSource = vi.hoisted(() => vi.fn());
vi.mock("@/vm/client", () => ({ checkSource }));
import { firstChoice } from "./form";

const strategy = (id: number, source: string) => ({ id, source }) as Strategy;
const answers: Record<string, Partial<CheckResult>> = { chart: { ok: true, kind: "chart" }, broken: { ok: false, kind: "trade" }, trade: { ok: true, kind: "trade" } };

describe("처음 골라 둘 전략", () => {
  beforeEach(() => {
    checkSource.mockReset().mockImplementation(async (source: string) => answers[source]);
  });

  it("차트 전략과 틀린 전략을 건너뛰고 돌릴 수 있는 첫 전략을 고른다", async () => {
    expect(await firstChoice([strategy(3, "chart"), strategy(2, "broken"), strategy(1, "trade"), strategy(9, "trade")])).toBe(1);
    expect(checkSource).toHaveBeenCalledTimes(3);
  });

  it("돌릴 수 있는 것이 없으면 맨 위의 것이고, 전략이 없으면 고르지 않는다", async () => {
    expect(await firstChoice([strategy(3, "chart"), strategy(2, "broken")])).toBe(3);
    expect(await firstChoice([])).toBeNull();
  });

  it("검사하지 못한 전략은 건너뛴다", async () => {
    checkSource.mockRejectedValueOnce(new Error("멈춤"));
    expect(await firstChoice([strategy(3, "trade"), strategy(2, "trade")])).toBe(2);
  });
});

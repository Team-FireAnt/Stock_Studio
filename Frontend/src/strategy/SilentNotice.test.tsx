// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it } from "vitest";
import type { LiveStrategy } from "@/lib/types";
import { SilentNotice } from "./SilentNotice";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const live: LiveStrategy = {
  id: "1", name: "시험 전략", state: "on", started_t: 1_798_592_400, judged_t: null, no_data_since: null, ended: null,
  request: { strategy_id: 1, source: "", codes: ["990010"], fee_pct: 0, tax_pct: 0 }, conditions: [], pending_orders: [], errors: [],
};
const shown = (change: Partial<LiveStrategy>) => {
  const box = document.createElement("div");
  act(() => createRoot(box).render(<SilentNotice live={{ ...live, ...change }} />));
  return box.textContent;
};

describe("판단하지 못하는 까닭", () => {
  it("잘 돌고 있으면 아무 말도 하지 않는다", () => {
    expect(shown({})).toBe("");
  });
  it("시세가 끊긴 것과 전략 프로그램이 멈춘 것을 다르게 말한다", () => {
    expect(shown({ no_data_since: 1_798_592_400 })).toContain("새 봉이 오지 않아요");
    const stopped = "10:00부터 전략을 돌리는 프로그램이 답하지 않아서 판단하지 못하고 있어요.";
    expect(shown({ no_data_since: 1_798_592_400, errors: [stopped] })).toBe(stopped);
  });
});

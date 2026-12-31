// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { marketState } from "@/lib/clock";
import { createStore, useStore, type Store } from "@/lib/store";
import type { Order } from "@/lib/types";
import { currentUser } from "@/lib/user";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const live = createStore<{ price: number | null; arrived: boolean }>({ price: null, arrived: false });
const post = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (original) => {
  const real = await original<typeof import("@/lib/api")>();
  return { ...real, api: { ...real.api, post } };
});
vi.mock("@/lib/market-socket", async (original) => ({ ...(await original<typeof import("@/lib/market-socket")>()), useQuote: () => (useStore(live).arrived ? {} : undefined) }));
vi.mock("@/lib/stocks", async (original) => ({ ...(await original<typeof import("@/lib/stocks")>()), useLiveStock: () => ({ code: "990010", name: "미리내반도체", price: useStore(live).price }) }));
vi.mock("@/strategy/account", () => ({
  AccountBadge: () => null, useConnection: () => ({ data: { kind: "paper" } }),
  useLiveAccount: () => ({ data: { orderable_cash: 1_000_000, holdings: [] } }),
}));
vi.mock("./detail", () => ({ useStockDetail: () => ({ data: { upper_limit: 130_000, lower_limit: 70_000 } }) }));
vi.mock("./orders", async (original) => ({ ...(await original<typeof import("./orders")>()), useConstitution: () => ({ data: undefined }), afterOrder: () => {} }));

import { createOrderHint, OrderPanel, type OrderHint } from "./OrderPanel";

let root: Root;
let place: HTMLElement;
let hint: Store<OrderHint | null>;
const box = (label: string) => place.querySelector<HTMLInputElement>(`input[aria-label="${label}"]`)!;
const price = (next: number | null, arrived = true) => act(async () => live.set({ price: next, arrived }));
const type = (label: string, value: string) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(box(label), value);
  box(label).dispatchEvent(new Event("input", { bubbles: true }));
});
const press = (name: string) => act(async () => [...place.querySelectorAll("button")].find((button) => button.textContent === name)!.click());

describe("주문 창의 가격", () => {
  beforeEach(async () => {
    live.set({ price: 100_000, arrived: false });
    marketState.set({ t: 0, day: "2026-12-30", is_today: true, session: "regular", holiday: null, next_open_t: null, last_tick_t: null, source: "sample" });
    currentUser.set({ id: 1, nickname: "시험" } as never);
    post.mockReset();
    hint = createOrderHint();
    place = document.body.appendChild(document.createElement("div"));
    root = createRoot(place);
    await act(async () => root.render(<MemoryRouter><OrderPanel code="990010" hint={hint} /></MemoryRouter>));
  });
  afterEach(async () => {
    await act(async () => root.unmount());
    place.remove();
  });

  it("손대기 전에는 지금 가격을 따라가고, 수량을 적으면 멈춘다", async () => {
    await price(100_100);
    expect(box("매수 가격").value).toBe("100,100");
    await price(100_200);
    expect(box("매수 가격").value).toBe("100,200");
    await type("수량", "3");
    await price(100_500);
    expect(box("매수 가격").value).toBe("100,200");
    expect(box("총 주문 금액").value).toBe("300,600");
  });

  it("저장해 둔 옛 가격에서는 멈추지 않는다. 실시간 가격이 온 뒤에 멈춘다", async () => {
    await type("수량", "3");
    await price(100_700);
    expect(box("매수 가격").value).toBe("100,700");
    await price(100_900);
    expect(box("매수 가격").value).toBe("100,700");
  });

  it("직접 적은 가격은 바꾸지 않고, 지우면 빈칸으로 둔다", async () => {
    await type("매수 가격", "99000");
    await price(100_300);
    expect(box("매수 가격").value).toBe("99,000");
    await type("매수 가격", "");
    await price(100_400);
    expect(box("매수 가격").value).toBe("");
  });

  it("호가를 누르면 그 가격을 넣는다", async () => {
    await act(async () => hint.set({ price: 99_800, at: 1 }));
    await price(100_400);
    expect(box("매수 가격").value).toBe("99,800");
  });

  it("주문을 내면 칸을 비우고 다시 지금 가격을 따라간다", async () => {
    post.mockResolvedValue({ id: 1, name: "미리내반도체", side: "buy", status: "waiting", shares: 3, filled_shares: 0 } as unknown as Order);
    await price(100_000);
    await type("매수 가격", "99000");
    await type("수량", "3");
    await press("매수하기");
    expect(post).toHaveBeenCalledWith("/api/orders", { code: "990010", side: "buy", order_type: "limit", limit_price: 99_000, shares: 3, trigger_price: null });
    expect(box("수량").value).toBe("");
    await price(100_600);
    expect(box("매수 가격").value).toBe("100,600");
  });

  it("호가 단위에 맞지 않으면 보내지 않고 맞춘 가격을 보여 준다", async () => {
    await type("매수 가격", "99050");
    await type("수량", "3");
    await press("매수하기");
    expect(post).not.toHaveBeenCalled();
    expect(box("매수 가격").value).toBe("99,100");
    expect(place.textContent).toContain("호가 단위에 맞지 않아서");
  });

  it("살 수 있는 만큼을 넘으면 까닭을 말하고 보내지 않는다", async () => {
    await price(100_000);
    await type("수량", "11");
    await press("매수하기");
    expect(post).not.toHaveBeenCalled();
    expect(place.textContent).toContain("9주");
  });
});

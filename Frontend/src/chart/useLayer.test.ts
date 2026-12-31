import { expect, it, vi } from "vitest";

const get = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get } }));

import { readAllOrders } from "./useLayer";

it("매매 기록은 앞의 것까지 모두 읽는다", async () => {
  const pages = [{ orders: [{ id: 9 }, { id: 8 }], more: true }, { orders: [{ id: 5 }], more: false }];
  get.mockImplementation(async () => pages[get.mock.calls.length - 1]);
  expect(await readAllOrders("990010")).toEqual([{ id: 9 }, { id: 8 }, { id: 5 }]);
  expect(get.mock.calls.map(([, params]) => params.before)).toEqual([undefined, 8]);
});

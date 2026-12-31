// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { usePaged } from "./paged";
import { forget, invalidate } from "./query";
import { toasts } from "./toast";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

interface Row { id: number; state: string }
let root: Root;
let seen: ReturnType<typeof usePaged<Row>>;
let rows: Row[];
let broken = false;
const asked: string[] = [];
const settle = () => act(async () => void (await new Promise((resolve) => setTimeout(resolve, 10))));
const ids = () => seen.items.map((row) => row.id);

function List({ params }: { params: { limit: number; kind?: string } }) {
  seen = usePaged<Row>("/api/rows", params, ({ list }: { list: Row[] | null }) => list, (row) => row.id);
  return null;
}
const show = async (params: { limit: number; kind?: string } = { limit: 2 }) => {
  await act(async () => root.render(<List params={params} />));
  await settle();
};

beforeEach(() => {
  root = createRoot(document.createElement("div"));
  rows = [5, 4, 3, 2, 1].map((id) => ({ id, state: "waiting" }));
  broken = false;
  asked.length = 0;
  vi.stubGlobal("fetch", async (address: string) => {
    asked.push(address);
    if (broken) return new Response(JSON.stringify({ error: { code: "down", message: "지금은 읽지 못해요." } }), { status: 503 });
    const url = new URL(address, "http://here.test");
    const before = Number(url.searchParams.get("before") ?? Infinity), limit = Number(url.searchParams.get("limit"));
    if (url.searchParams.get("kind") === "none") return Response.json({ list: null, more: false });
    const found = rows.filter((row) => row.id < before);
    return Response.json({ list: found.slice(0, limit), more: found.length > limit });
  });
});
afterEach(() => {
  act(() => root.unmount());
  forget(() => true);
  toasts.set([]);
  vi.unstubAllGlobals();
});

it("누르면 다음 쪽을 이어 받고, 다 받으면 더 없다고 한다", async () => {
  await show();
  expect([ids(), seen.more]).toEqual([[5, 4], true]);
  await act(async () => seen.loadMore());
  await settle();
  expect([ids(), seen.more, seen.busy]).toEqual([[5, 4, 3, 2], true, false]);
  await act(async () => seen.loadMore());
  await settle();
  expect([ids(), seen.more]).toEqual([[5, 4, 3, 2, 1], false]);
});

it("이어 받은 뒤 새 것이 와도 가운데가 빠지지 않고, 옛 것의 바뀐 상태도 보인다", async () => {
  await show();
  await act(async () => seen.loadMore());
  await settle();
  rows = [{ id: 7, state: "waiting" }, { id: 6, state: "waiting" }, ...rows.map((row) => (row.id === 3 ? { ...row, state: "filled" } : row))];
  await act(async () => invalidate((key) => key.startsWith("/api/rows")));
  await settle();
  expect(ids()).toEqual([7, 6, 5, 4]);
  await act(async () => seen.loadMore());
  await settle();
  expect(ids()).toEqual([7, 6, 5, 4, 3, 2]);
  expect(seen.items[4].state).toBe("filled");
});

it("이어 받다가 실패하면 받은 것은 두고 까닭을 알린다. 다시 누르면 이어진다", async () => {
  await show();
  broken = true;
  await act(async () => seen.loadMore());
  await settle();
  expect([ids(), seen.more, seen.busy]).toEqual([[5, 4], true, false]);
  expect(toasts.get().map((toast) => toast.text)).toEqual(["지금은 읽지 못해요."]);
  broken = false;
  await act(async () => seen.loadMore());
  await settle();
  expect(ids()).toEqual([5, 4, 3, 2]);
});

it("거르는 조건을 바꾸면 첫 쪽부터 읽고, 돌아오면 보던 만큼 보인다", async () => {
  await show();
  await act(async () => seen.loadMore());
  await settle();
  await show({ limit: 2, kind: "x" });
  expect(ids()).toEqual([5, 4]);
  await show();
  expect(ids()).toEqual([5, 4, 3, 2]);
});

it("받는 곳이 없으면 빈 목록과 가린다", async () => {
  await show({ limit: 2, kind: "none" });
  expect([ids(), seen.known, seen.more]).toEqual([[], false, false]);
});

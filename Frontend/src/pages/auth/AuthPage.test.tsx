// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { currentUser, useRequireLogin } from "@/lib/user";

const post = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (original) => {
  const real = await original<typeof import("@/lib/api")>();
  return { ...real, api: { ...real.api, post } };
});

import AuthPage from "./AuthPage";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function Star() {
  const allowed = useRequireLogin();
  return <button type="button" onClick={() => allowed()}>관심 종목에 담기</button>;
}

function Arrived() {
  const { pathname, search } = useLocation();
  return <>도착한 곳 {pathname + search}</>;
}

describe("로그인 화면의 안내", () => {
  let root: Root;
  let place: HTMLElement;
  const open = (entry: string | { pathname: string; search: string; state: unknown }) => act(async () => root.render(
    <MemoryRouter initialEntries={[entry]}><Routes><Route path="/" element={<Star />} /><Route path="/login" element={<AuthPage mode="login" />} /><Route path="/signup" element={<AuthPage mode="signup" />} /><Route path="/stock/:code" element={<Arrived />} /></Routes></MemoryRouter>,
  ));
  beforeEach(() => {
    currentUser.set(null);
    place = document.body.appendChild(document.createElement("div"));
    root = createRoot(place);
  });
  afterEach(async () => {
    await act(async () => root.unmount());
    place.remove();
  });

  it("스스로 누르고 왔으면 까닭을 말하지 않는다", async () => {
    await open("/login?next=%2F");
    expect(place.querySelector("h1")!.textContent).toBe("로그인");
    expect(place.textContent).not.toContain("로그인한 뒤에");
  });

  it("로그인이 필요한 화면에서 보냈으면 그렇다고 말한다", async () => {
    await open({ pathname: "/login", search: "?next=%2Fmy", state: { sentFor: "page" } });
    expect(place.textContent).toContain("이 화면은 로그인한 뒤에 볼 수 있어요.");
  });

  it("메일의 링크로 가입을 마치면 처음에 보던 화면으로 간다", async () => {
    post.mockResolvedValue({ user: { id: 1, email: "a@example.com", nickname: "가", created: 0 } });
    await open("/signup?next=%2Fstock%2F990010%3Forder%3Dbuy");
    await act(async () => {
      for (const input of place.querySelectorAll("input")) {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, input.type === "email" ? "a@example.com" : "지어낸 것 12345");
        input.dispatchEvent(new Event("input", { bubbles: true }));
      }
    });
    await act(async () => place.querySelector("form")!.requestSubmit());
    expect(place.textContent).toContain("메일");
    await act(async () => root.unmount()); // 메일의 링크는 새 창에서 열린다
    root = createRoot(place);
    await open("/login?verify=abc");
    await act(async () => {});
    if (!place.textContent!.includes("도착한 곳")) await act(async () => place.querySelector<HTMLButtonElement>("button.primary")!.click());
    expect(place.textContent).toBe("도착한 곳 /stock/990010?order=buy");
  });

  it("볼 수는 있는 화면에서 하려던 일 때문에 왔으면 다르게 말한다", async () => {
    await open("/");
    await act(async () => place.querySelector("button")!.click());
    expect(place.textContent).toContain("그 일은 로그인한 뒤에 할 수 있어요.");
  });
});

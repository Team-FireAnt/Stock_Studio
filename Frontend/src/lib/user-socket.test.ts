import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeSocket } from "./fake-socket";
import type { User } from "./types";

const invalidated: ((key: string) => boolean)[] = [];
vi.mock("./query", async (original) => ({ ...(await original<object>()), invalidate: (which: (key: string) => boolean) => invalidated.push(which) }));

const { latest } = FakeSocket;
const member: User = { id: 7, email: "a@example.com", nickname: "가", created: 0 };
const readAgain = (key: string) => invalidated.some((which) => which(key));

describe("내 소식 연결", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.resetModules();
    FakeSocket.all = [];
    vi.stubGlobal("WebSocket", FakeSocket);
    vi.stubGlobal("location", { protocol: "http:", host: "localhost" });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  const start = async (user: User | null) => {
    const { signedIn } = await import("./user");
    const socket = await import("./user-socket");
    signedIn(user);
    socket.startUserSocket();
    latest().open();
    latest().say({ type: "hello", user });
    invalidated.length = 0;
    return socket;
  };

  it("끊겼다 이어지면 그사이 바뀌었을 수 있는 것을 모두 다시 읽는다", async () => {
    const socket = await start(member);
    socket.watchGraph("company:990010");
    expect(socket.userLink.get()).toBe("open");
    latest().end(1006);
    expect(socket.userLink.get()).toBe("lost");
    vi.advanceTimersByTime(1_000);
    latest().open();
    expect(JSON.parse(latest().sent[0])).toEqual({ type: "watch", community: [], graph: ["company:990010"] });
    latest().say({ type: "hello", user: member });
    for (const key of ["/api/account", "/api/orders?limit=50#list", "/api/community/990010/posts?limit=10", "/api/graph?id=company%3A990010", "/api/relations?code=990010"]) expect(readAgain(key), key).toBe(true);
    expect(readAgain("/api/graph?id=company%3A990020")).toBe(false);
    expect(readAgain("/api/graph?id=company%3A990010&at=2026-05-13")).toBe(false); // 지난 때의 답은 바뀌지 않는다
    expect(socket.userLink.get()).toBe("open");
  });

  it("다른 창에서 거래 헌법을 바꾸거나 주문이 나면 한도와 오늘 쓴 금액을 다시 읽는다", async () => {
    await start(member);
    latest().say({ type: "constitution" });
    expect(readAgain("/api/constitution")).toBe(true);
    expect(readAgain("/api/orders?limit=50#list")).toBe(false);
    invalidated.length = 0;
    latest().say({ type: "order", order: { id: 1 } });
    for (const key of ["/api/constitution", "/api/orders?limit=50#list", "/api/live/report"]) expect(readAgain(key), key).toBe(true);
  });

  it("서버가 꺼져 있을 때 연 화면도 이어지면 로그인한 사람을 안다", async () => {
    const { currentUser } = await import("./user");
    await start(null);
    const count = FakeSocket.all.length;
    latest().end(1006);
    vi.advanceTimersByTime(1_000);
    latest().open();
    latest().say({ type: "hello", user: member });
    expect(currentUser.get()).toEqual(member);
    expect(FakeSocket.all).toHaveLength(count + 1); // 이미 그 사람의 연결이라 새로 잇지 않는다
  });
});

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, onLoginRequired, reasonOf, withParams } from "./api";

const answers = (status: number, body?: unknown) => vi.fn(async () => new Response(body === undefined ? null : typeof body === "string" ? body : JSON.stringify(body), { status }));
/** 그만두라고 할 때까지 답하지 않는 서버. */
const silent = () => vi.fn((_path: string, options: RequestInit) => new Promise<Response>((_, reject) => {
  options.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
}));
const failure = (promise: Promise<unknown>): Promise<ApiError> => promise.then(() => { throw new Error("실패해야 한다"); }, (error: ApiError) => error);

describe("서버에 묻기", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("빈 값은 주소에 적지 않는다", () => {
    expect(withParams("/api/orders", { code: "990010", before: null, status: undefined, word: "", open: false, limit: 0 })).toBe("/api/orders?code=990010&open=false&limit=0");
    expect(withParams("/api/orders", { before: null })).toBe("/api/orders");
  });

  it("바꾸는 요청에만 표시를 붙인다", async () => {
    const fetch = answers(200, { ok: true });
    vi.stubGlobal("fetch", fetch);
    await api.get("/api/account");
    await api.post("/api/orders", { code: "990010" });
    const [[, read], [, write]] = fetch.mock.calls as unknown as [string, RequestInit][];
    expect(read.headers).toEqual({ Accept: "application/json" });
    expect(write.headers).toMatchObject({ "X-Requested-With": "stock-studio", "Content-Type": "application/json" });
    expect(write.body).toBe('{"code":"990010"}');
  });

  it("내용이 없는 답도 받는다", async () => {
    vi.stubGlobal("fetch", answers(204));
    await expect(api.delete("/api/strategies/1")).resolves.toBeUndefined();
  });

  it("서버가 준 까닭과 함께 온 값을 그대로 전한다", async () => {
    vi.stubGlobal("fetch", answers(422, { error: { code: "bad_price", message: "호가 단위에 맞지 않아요." }, near: [100, 105] }));
    const error = await failure(api.post("/api/orders", {}));
    expect(error).toMatchObject({ status: 422, code: "bad_price", message: "호가 단위에 맞지 않아요.", permanent: true });
    expect(error.body.near).toEqual([100, 105]);
  });

  it("JSON이 아닌 답은 우리말 까닭으로 바꾼다", async () => {
    vi.stubGlobal("fetch", answers(502, "<html>Bad Gateway</html>"));
    const error = await failure(api.get("/api/account"));
    expect(error).toMatchObject({ status: 502, code: "http_502", permanent: false });
    expect(error.message).not.toContain("html");
  });

  it("로그인이 풀린 것을 알린다. 비밀번호가 틀린 것은 알리지 않는다", async () => {
    const told = vi.fn();
    const stop = onLoginRequired(told);
    vi.stubGlobal("fetch", answers(401, { error: { code: "bad_credentials", message: "메일 주소나 비밀번호가 달라요." } }));
    await failure(api.post("/api/auth/login", {}));
    expect(told).not.toHaveBeenCalled();
    vi.stubGlobal("fetch", answers(401, { error: { code: "login_required", message: "로그인해 주세요." } }));
    await failure(api.get("/api/account"));
    expect(told).toHaveBeenCalledTimes(1);
    stop();
  });

  it("답이 끝내 오지 않으면 기다리기를 그만두고, 바꾸는 요청이면 처리됐을 수도 있다고 말한다", async () => {
    vi.stubGlobal("fetch", silent());
    const read = failure(api.get("/api/account"));
    const write = failure(api.post("/api/orders", {}));
    await vi.advanceTimersByTimeAsync(19_000);
    let waiting = true;
    void read.then(() => (waiting = false));
    await vi.advanceTimersByTimeAsync(0);
    expect(waiting).toBe(true);
    await vi.advanceTimersByTimeAsync(1_000);
    expect(await read).toMatchObject({ code: "late", permanent: false });
    expect((await write).message).toContain("처리됐을 수도");
  });

  it("기다릴 시간을 늘려 물을 수 있다", async () => {
    vi.stubGlobal("fetch", silent());
    const asked = failure(api.post("/api/ask", {}, undefined, 60_000));
    let waiting = true;
    void asked.then(() => (waiting = false));
    await vi.advanceTimersByTimeAsync(59_000);
    expect(waiting).toBe(true);
    await vi.advanceTimersByTimeAsync(1_000);
    expect(await asked).toMatchObject({ code: "late" });
  });

  it("화면이 그만둔 것은 실패로 바꾸지 않는다", async () => {
    vi.stubGlobal("fetch", silent());
    const controller = new AbortController();
    const asked = api.get("/api/account", undefined, controller.signal).catch((error: unknown) => error);
    controller.abort();
    const error = await asked;
    expect(error).not.toBeInstanceOf(ApiError);
    expect((error as Error).name).toBe("AbortError");
  });

  it("서버에 닿지 못하면 인터넷 연결을 말한다", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    const error = await failure(api.get("/api/account"));
    expect(error).toMatchObject({ status: 0, code: "offline", permanent: false });
    expect(reasonOf(error)).toContain("인터넷");
    expect(reasonOf("이상한 것")).toBe("알 수 없는 문제가 생겼어요.");
  });
});

// 서버에 묻는 길은 이 파일 하나다. 주소는 늘 같은 출처의 /api/… 이다(FE-RULE-06).

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly body: Record<string, unknown>;
  constructor(status: number, code: string, message: string, body: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.body = body;
  }
  /** 다시 물어도 같은 답이 오는 실패. 이때는 다시 시도 단추를 두지 않는다(FE-UI-04). */
  get permanent(): boolean {
    return this.status >= 400 && this.status < 500 && this.status !== 408 && this.status !== 429;
  }
}

export type Params = Record<string, string | number | boolean | null | undefined>;

export function withParams(path: string, params?: Params): string {
  if (!params) return path;
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== null && value !== undefined && value !== "") query.set(key, String(value));
  }
  const text = query.toString();
  return text ? `${path}?${text}` : path;
}

const loginListeners = new Set<() => void>();
/** 로그인이 풀린 것을 알게 되면 부른다. */
export function onLoginRequired(listener: () => void): () => void {
  loginListeners.add(listener);
  return () => loginListeners.delete(listener);
}

const WAIT = 20_000;
/** AI에게 묻는 요청. 서버가 고쳐 달라고 되묻는 것까지 2분을 기다린다. */
export const AI_WAIT = 130_000;

async function request<T>(method: string, path: string, body?: unknown, signal?: AbortSignal, wait = WAIT): Promise<T> {
  // 답이 끝내 오지 않으면 화면이 까닭 없이 멈춰 보인다. 기다리는 시간을 정해 둔다.
  const controller = new AbortController();
  const stop = () => controller.abort();
  if (signal?.aborted) stop();
  signal?.addEventListener("abort", stop);
  const timer = setTimeout(stop, wait);
  let response: Response;
  let text = "";
  try {
    response = await fetch(path, {
      method,
      signal: controller.signal,
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        ...(method !== "GET" && { "X-Requested-With": "stock-studio" }),
        ...(body !== undefined && { "Content-Type": "application/json" }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (response.status !== 204) text = await response.text();
  } catch (error) {
    if (signal?.aborted) throw error;
    if (controller.signal.aborted) throw new ApiError(0, "late", method === "GET" ? "서버의 답이 늦어요. 잠시 뒤에 다시 해 주세요." : "서버의 답이 늦어요. 처리됐을 수도 있으니 목록에서 먼저 확인해 주세요.");
    throw new ApiError(0, "offline", "서버에 닿지 못했어요. 인터넷 연결을 확인해 주세요.");
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", stop);
  }
  if (response.status === 204) return undefined as T;
  let answer: unknown = null;
  try {
    answer = text ? JSON.parse(text) : null;
  } catch {
    answer = null;
  }
  if (response.ok) return answer as T;
  const record = (answer && typeof answer === "object" ? answer : {}) as Record<string, unknown>;
  const problem = (record.error && typeof record.error === "object" ? record.error : {}) as Record<string, unknown>;
  const code = typeof problem.code === "string" ? problem.code : `http_${response.status}`;
  const message = typeof problem.message === "string" ? problem.message : defaultMessage(response.status);
  if (response.status === 401 && code === "login_required") for (const listener of loginListeners) listener();
  throw new ApiError(response.status, code, message, record);
}

function defaultMessage(status: number): string {
  if (status === 502 || status === 503 || status === 504) return "서버가 아직 켜지지 않았거나 쉬고 있어요.";
  if (status === 404) return "찾는 것이 없어요.";
  if (status >= 500) return "서버에서 문제가 생겼어요. 잠시 뒤에 다시 해 주세요.";
  return "요청을 처리하지 못했어요.";
}

export const api = {
  get: <T>(path: string, params?: Params, signal?: AbortSignal) => request<T>("GET", withParams(path, params), undefined, signal),
  post: <T>(path: string, body?: unknown, signal?: AbortSignal, wait?: number) => request<T>("POST", path, body ?? {}, signal, wait),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, body ?? {}),
  delete: <T>(path: string) => request<T>("DELETE", path),
};

/** 사람에게 보여 줄 까닭 한 문장. */
export function reasonOf(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return "알 수 없는 문제가 생겼어요.";
}

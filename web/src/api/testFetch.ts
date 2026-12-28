import type * as Client from './client';

/**
 * 테스트에서만 쓴다. 받을 곳이 아직 없는 요청(client.ts)을 가짜 fetch 로 보내게 바꿔서, 답을 다루는 로직을 시험한다.
 * 쓰는 법: vi.mock('../api/client', async (real) => (await import('../api/testFetch')).withFetch(await real()));
 */
export function withFetch(real: typeof Client): typeof Client {
  const { ApiError } = real;
  async function request<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
    let res: Response;
    try {
      res = await fetch(`/api${path}`, {
        method, signal,
        headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch (e) {
      if (signal?.aborted) throw e;
      throw new ApiError('서버에 연결하지 못했어요.', 0);
    }
    if (res.status === 204) return undefined as T;
    const data: unknown = await res.json().catch(() => null);
    if (signal?.aborted) throw signal.reason;
    if (!res.ok) {
      const detail = (data as { detail?: unknown } | null)?.detail;
      throw new ApiError(typeof detail === 'string' ? detail : `요청을 처리하지 못했어요 (${res.status}).`, res.status);
    }
    return data as T;
  }
  return {
    ...real,
    api: {
      get: (path, signal) => request('GET', path, undefined, signal),
      post: (path, body = {}, signal) => request('POST', path, body, signal),
      put: (path, body = {}) => request('PUT', path, body),
      del: (path) => request('DELETE', path),
    },
  };
}

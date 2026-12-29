import { ApiError } from './client';

/**
 * 시세 서버에 묻는다(#88). 주소는 /market 으로 시작하고, 개발 서버(vite.config.ts)가 .env 에 적은 서버로 넘기면서 열쇠를 붙인다.
 * 그래서 서버 주소와 열쇠는 화면 코드에 들어가지 않는다.
 */
export const MARKET = '/market';

const UNREACHED = '시세 서버에 연결하지 못했어요. .env 의 서버 주소를 확인해 주세요.';

/** 시각을 "2026-12-24T09:00:00+09:00" 으로 적는다. 서버는 한국 시각으로 받는다 */
export const isoKst = (t: number) => `${new Date((t + 9 * 3_600) * 1_000).toISOString().slice(0, 19)}+09:00`;

/** "2026-12-24T09:00:00+09:00" → 초 */
export const epochOf = (iso: string) => Date.parse(iso) / 1_000;

/** 주소를 만든다. 비어 있는 값은 빼고, 시각의 + 는 URLSearchParams 가 %2B 로 바꾼다 */
export function marketUrl(path: string, params: Record<string, string | number | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== '') q.set(k, String(v));
  const text = q.toString();
  return `${MARKET}${path}${text ? `?${text}` : ''}`;
}

export const marketGet = <T>(path: string, params: Record<string, string | number | undefined>, signal?: AbortSignal): Promise<T> =>
  ask<T>(marketUrl(path, params), { signal });

/** 값을 JSON 으로 보낸다. 전략을 검사하고 실행해 달라는 요청(#89)이 쓴다 */
export const marketPost = <T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> =>
  ask<T>(marketUrl(path, {}), { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body), signal });

/** 지워 달라고 한다. 켜 둔 전략을 끌 때 쓴다(#115) */
export const marketDelete = <T>(path: string, params: Record<string, string | number | undefined>, signal?: AbortSignal): Promise<T> =>
  ask<T>(marketUrl(path, params), { method: 'DELETE', signal });

async function ask<T>(url: string, init: RequestInit): Promise<T> {
  const { signal } = init;
  let res: Response;
  try {
    res = await fetch(url, init);
  } catch (e) {
    if (signal?.aborted) throw e;
    throw new ApiError(UNREACHED, 0);
  }
  const data: unknown = await res.json().catch(() => null);
  if (signal?.aborted) throw signal.reason;
  // 서버 주소를 적지 않았으면 개발 서버가 화면 파일을 대신 준다. JSON 이 아니므로 연결하지 못한 것이다
  if (res.ok && data === null) throw new ApiError(UNREACHED, 0);
  if (res.ok) return data as T;
  if (res.status === 403) throw new ApiError('시세 서버의 열쇠가 없거나 틀려요. .env 의 열쇠를 확인해 주세요.', 403);
  if (res.status === 502) throw new ApiError('시세 서버가 데이터를 읽지 못했어요. 잠시 뒤에 다시 해 주세요.', 502);
  const detail = (data as { detail?: unknown } | null)?.detail;
  // 값이 틀리면 서버가 틀린 칸마다 까닭(msg)을 목록으로 준다
  const reasons = Array.isArray(detail) ? detail.map((d: { msg?: unknown }) => d.msg).filter((m): m is string => typeof m === 'string').map((m) => m.replace(/^Value error, /, '')).join(' ') : '';
  throw new ApiError(typeof detail === 'string' ? detail : reasons || `요청을 처리하지 못했어요 (${res.status}).`, res.status);
}

import { afterEach, describe, expect, it, vi } from 'vitest';
import { isUnlinked } from './client';
import { checkStrategy, runStrategy } from './strategyRequests';

const answer = (status: number, body: unknown) =>
  vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } }));

afterEach(() => vi.unstubAllGlobals());

describe('전략 요청(#89)', () => {
  it('코드 검사는 코드만 시세 서버의 /strategy/check 로 보낸다', async () => {
    const fetched = answer(200, { ok: true, interval: '1m', errors: [] });
    vi.stubGlobal('fetch', fetched);
    expect(await checkStrategy('strategy')).toEqual({ ok: true, interval: '1m', errors: [] });
    const [url, init] = fetched.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('/market/strategy/check');
    expect(init.method).toBe('POST');
    expect(JSON.parse(String(init.body))).toEqual({ source: 'strategy' });
  });

  it('실행은 사고파는 종목 모두와 기준 종목, 처음에 가진 돈을 함께 보낸다', async () => {
    const fetched = answer(200, { ok: true });
    vi.stubGlobal('fetch', fetched);
    await runStrategy({ source: 's', codes: ['095610', '042700'], leader: '000660', from: '2026-12-22', to: '2026-12-24', cash: 10_000_000, fee_pct: 0.015, tax_pct: 0.2 });
    const [url, init] = fetched.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('/market/strategy/run');
    expect(JSON.parse(String(init.body))).toEqual({ source: 's', codes: ['095610', '042700'], leader: '000660', from: '2026-12-22', to: '2026-12-24', cash: 10_000_000, fee_pct: 0.015, tax_pct: 0.2 });
  });

  it('trace 를 적으면 그 종목의 봉마다 조건 값을 물어본다(#117)', async () => {
    const fetched = answer(200, { ok: true, trace: [] });
    vi.stubGlobal('fetch', fetched);
    const trace = { code: '042700', from: '2026-12-24T10:00:00+09:00', to: '2026-12-24T10:40:00+09:00' };
    await runStrategy({ source: 's', codes: ['042700'], leader: null, from: '2026-12-24', to: '2026-12-24', cash: 10_000_000, fee_pct: 0, tax_pct: 0, trace });
    expect(JSON.parse(String((fetched.mock.calls[0] as unknown as [string, RequestInit])[1].body)).trace).toEqual(trace);
  });

  it('기준 종목을 쓰지 않는 전략은 leader 를 null 로 보낸다', async () => {
    const fetched = answer(200, { ok: true });
    vi.stubGlobal('fetch', fetched);
    await runStrategy({ source: 's', codes: ['095610'], leader: null, from: '2026-12-24', to: '2026-12-24', cash: 10_000_000, fee_pct: 0.015, tax_pct: 0.2 });
    expect(JSON.parse(String((fetched.mock.calls[0] as unknown as [string, RequestInit])[1].body)).leader).toBeNull();
  });

  it('서버가 주소를 아직 만들지 않았으면 "아직 연결되지 않았어요"로 끝난다', async () => {
    vi.stubGlobal('fetch', answer(404, { detail: 'Not Found' }));
    expect(isUnlinked(await checkStrategy('s').catch((e: unknown) => e))).toBe(true);
    expect(isUnlinked(await runStrategy({ source: 's', codes: ['095610'], leader: null, from: '2026-12-24', to: '2026-12-24', cash: 10_000_000, fee_pct: 0.015, tax_pct: 0.2 }).catch((e: unknown) => e))).toBe(true);
  });

  it('그 밖의 실패는 서버가 적은 까닭을 그대로 알린다', async () => {
    vi.stubGlobal('fetch', answer(422, { detail: '기간이 너무 길어요' }));
    expect(await checkStrategy('s').catch((e: unknown) => (e as Error).message)).toBe('기간이 너무 길어요');
  });
});

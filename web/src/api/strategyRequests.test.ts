import { afterEach, describe, expect, it, vi } from 'vitest';
import type { TeamCandle } from './candles';
import { isUnlinked } from './client';
import { checkStrategy, runStrategy, usesRelations } from './strategyRequests';
import { ran } from './testVm';
import { forgetCandles } from './vmCandles';

vi.mock('./vm', () => import('./testVm'));

const BUYS = 'guard { stop_loss = 3% }\n\non candle(1m) {\n    if close > sma(close[1], 3) { buy(10주) }\n}\n';
const iso = (minute: number) => `2026-12-24T09:${String(minute).padStart(2, '0')}:00+09:00`;
const candle = (code: string, minute: number, close: number): TeamCandle => ({
  code, time: iso(minute), bar_close_time: iso(minute + 1), session: 'regular',
  open: close, high: close, low: close, close, volume: 10, traded_value: close * 10, prev_close: 80_000,
});
/** 09:00 부터 1분에 하나씩, 적은 종가대로 만든 봉 */
const bars = (code: string, closes: number[]) => closes.map((close, minute) => candle(code, minute, close));

/** 가짜 시세 서버. /candles 는 종목마다 정해 둔 봉을 주고, 물은 주소를 적어 둔다 */
function server(candles: Record<string, TeamCandle[]>, run?: unknown) {
  const asked: { url: string; body: unknown }[] = [];
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    asked.push({ url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    if (url.includes('/strategy/run')) return new Response(JSON.stringify(run ?? null), { status: run ? 200 : 404 });
    const code = new URL(url, 'http://test').searchParams.get('code') ?? '';
    return new Response(JSON.stringify({ candles: candles[code] ?? [], more: false }));
  });
  return asked;
}

const request = { source: BUYS, codes: ['042700'], leader: null, from: '2026-12-24', to: '2026-12-24', cash: 10_000_000, fee_pct: 0.015, tax_pct: 0.2 };

afterEach(() => {
  vi.unstubAllGlobals();
  ran.length = 0;
  forgetCandles();
});

describe('전략 요청(#89)을 브라우저의 VM 으로(#139)', () => {
  it('코드 검사는 서버에 묻지 않고 VM 이 답한다', async () => {
    const asked = server({});
    expect(await checkStrategy(BUYS)).toEqual({ ok: true, interval: '1m', errors: [] });
    expect(await checkStrategy('guard { stop_loss = 3% }\non candle(5m) { if close > open { buy(1주) } }')).toMatchObject({ ok: true, interval: '5m' });
    expect(asked).toEqual([]);
  });

  it('틀린 코드는 줄과 칸, 에러 이름을 알려 준다', async () => {
    const checked = await checkStrategy('guard { stop_loss = 3% }\non candle(1m) {\n    if nothing > 1 { buy(1주) }\n}\n');
    expect(checked).toMatchObject({ ok: false, interval: null, errors: [{ line: 3, type: 'E_NAME' }] });
  });

  it('실행은 그 기간의 봉을 /candles 로 읽어 VM 에 넣는다. from 과 to 는 넣지 않는다', async () => {
    const asked = server({ '042700': bars('042700', [80_000, 80_000, 80_000, 80_000, 80_500, 80_600, 80_700]) });
    const result = await runStrategy(request);
    expect(asked.map((a) => new URL(a.url, 'http://test').pathname)).toEqual(['/market/candles']);
    const query = new URL(asked[0]!.url, 'http://test').searchParams;
    expect([query.get('code'), query.get('interval'), query.get('before')]).toEqual(['042700', '1m', '2026-12-25T00:00:00+09:00']);
    expect(Object.keys(ran[0]!).sort()).toEqual(['candles', 'cash', 'codes', 'fee_pct', 'leader', 'source', 'tax_pct']);
    expect(ran[0]!.candles).toHaveLength(7);
    expect(result).toMatchObject({ ok: true, interval: '1m', errors: [] });
    expect(result.fills[0]).toMatchObject({ code: '042700', side: 'buy', shares: 10, price: 80_600 });
    expect(result.equity!.length).toBeGreaterThan(0);
  });

  it('기준 종목의 봉도 함께 읽어 넣는다', async () => {
    const asked = server({ '042700': bars('042700', [80_000, 80_000, 80_000, 80_000]), '000660': bars('000660', [1_150_000, 1_151_000]) });
    await runStrategy({ ...request, leader: '000660' });
    expect(asked.map((a) => new URL(a.url, 'http://test').searchParams.get('code')).sort()).toEqual(['000660', '042700']);
    expect(ran[0]!.leader).toBe('000660');
    expect(ran[0]!.candles).toHaveLength(6);
  });

  it('기간 밖의 봉과 아직 끝나지 않은 봉은 넣지 않는다', async () => {
    const early = { ...candle('042700', 0, 79_000), time: '2026-12-23T15:29:00+09:00', bar_close_time: '2026-12-23T15:30:00+09:00' };
    const forming = { ...candle('042700', 5, 81_000), time: '2999-01-01T09:00:00+09:00', bar_close_time: '2999-01-01T09:01:00+09:00' };
    server({ '042700': [early, ...bars('042700', [80_000, 80_000]), forming] });
    await runStrategy(request);
    expect(ran[0]!.candles.map((c) => c.close)).toEqual([80_000, 80_000]);
  });

  it('지난 기간의 봉은 한 번만 읽는다', async () => {
    const asked = server({ '042700': bars('042700', [80_000, 80_000, 80_000, 80_000]) });
    await runStrategy(request);
    await runStrategy({ ...request, cash: 5_000_000 });
    expect(asked).toHaveLength(1);
    expect(ran).toHaveLength(2);
  });

  it('trace 와 drawings 는 그대로 VM 에 넘긴다(#117, #136)', async () => {
    server({ '042700': bars('042700', [80_000, 80_000, 80_000, 80_000, 80_500, 80_600]) });
    const trace = { code: '042700', from: iso(1), to: iso(6) };
    const result = await runStrategy({ ...request, trace, drawings: false });
    expect(ran[0]).toMatchObject({ trace, drawings: false });
    expect(result.trace).toHaveLength(6);
    expect(result.plots).toEqual([]);
  });

  it('틀린 코드는 봉을 읽지 않고, 실패한 답을 같은 모양으로 준다', async () => {
    const asked = server({});
    const result = await runStrategy({ ...request, source: 'on candle(1m) {\n    x = \n}' });
    expect(asked).toEqual([]);
    expect(result).toMatchObject({ ok: false, fills: [], equity: [] });
    expect(result.errors[0]!.line).toBe(2);
  });

  it('봉이 없는 종목은 살 때가 없었던 것처럼 보이지 않게 에러로 알린다', async () => {
    server({});
    const result = await runStrategy(request);
    expect(result.ok).toBe(false);
    expect(result.errors[0]!.message).toContain('042700');
  });

  it('공급사나 고객사를 쓰는 전략은 시세 서버가 돌린다', async () => {
    const source = 'guard { stop_loss = 3% }\non candle(1m) { if stock in leader.suppliers { buy(1주) } }';
    expect([usesRelations(source), usesRelations(BUYS)]).toEqual([true, false]);
    const asked = server({}, { ok: true });
    const sent = { ...request, source, leader: '000660' };
    expect(await runStrategy(sent)).toEqual({ ok: true });
    expect(asked).toEqual([{ url: '/market/strategy/run', body: sent }]);
    expect(ran).toEqual([]);
  });

  it('서버에 그 주소가 없으면 "아직 연결되지 않았어요"로 끝난다', async () => {
    server({});
    const source = 'on candle(1m) { if stock in leader.customers { alert("x") } }';
    expect(isUnlinked(await runStrategy({ ...request, source }).catch((e: unknown) => e))).toBe(true);
  });
});

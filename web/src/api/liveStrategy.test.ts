import { afterEach, describe, expect, it, vi } from 'vitest';
import { isUnlinked } from './client';
import { emptyResult, LiveGone, LiveRefused, LiveTaken, listLive, mergeLive, readLive, startLive, stopLive } from './liveStrategy';
import type { TeamResult } from './strategyResult';

const answer = (status: number, body: unknown) =>
  vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } }));
const sent = (fetched: ReturnType<typeof answer>) => fetched.mock.calls[0] as unknown as [string, RequestInit];
const failure = <T,>(job: Promise<T>) => job.then(() => null, (e: unknown) => e);

const REQUEST = { source: 'buy(1주)', codes: ['095610', '042700'], leader: '000660', cash: 10_000_000, fee_pct: 0.015, tax_pct: 0.2 };
const at = (minute: number) => `2026-12-29T10:${String(minute).padStart(2, '0')}:00+09:00`;
const result = (patch: Partial<TeamResult>): TeamResult => ({ ...emptyResult(), interval: '1m', ...patch });
const plot = (code: string, name: string, ...values: number[]) => ({
  code, name, color: '', panel: '', unit: '원' as const, points: values.map((value) => ({ bar_close_time: at(value), value })),
});

afterEach(() => vi.unstubAllGlobals());

describe('전략 켜 두기 요청(#115)', () => {
  it('켤 때는 기간 없이 코드와 종목, 돈을 /strategy/live 로 보내고 번호를 받는다', async () => {
    const fetched = answer(200, { ok: true, id: 'abc', errors: [] });
    vi.stubGlobal('fetch', fetched);
    expect(await startLive(REQUEST)).toBe('abc');
    const [url, init] = sent(fetched);
    expect(url).toBe('/market/strategy/live');
    expect(init.method).toBe('POST');
    expect(JSON.parse(String(init.body))).toEqual(REQUEST);
  });

  it('코드가 틀리면 줄 번호와 까닭을 알린다', async () => {
    vi.stubGlobal('fetch', answer(200, { ok: false, id: null, errors: [{ line: 3, column: 5, type: 'E_PARSE', message: '괄호가 닫히지 않았어요' }] }));
    const e = await failure(startLive(REQUEST));
    expect(e).toBeInstanceOf(LiveRefused);
    expect((e as Error).message).toBe('3번째 줄: 괄호가 닫히지 않았어요');
  });

  it('같은 종류가 이미 켜져 있으면(409) 먼저 끄라고 알린다', async () => {
    vi.stubGlobal('fetch', answer(409, { detail: '이미 켜져 있는 매매 전략이 있습니다. 먼저 꺼 주세요.' }));
    const e = await failure(startLive(REQUEST, 'trade'));
    expect(e).toBeInstanceOf(LiveTaken);
    expect((e as Error).message).toBe('이미 켜져 있는 매매 전략이 있어요. 켜 둔 것을 먼저 꺼 주세요.');
  });

  it('서버에 켜 두는 주소가 아직 없으면(404) "아직 연결되지 않았어요"로 끝난다', async () => {
    vi.stubGlobal('fetch', answer(404, { detail: 'Not Found' }));
    expect(isUnlinked(await failure(startLive(REQUEST)))).toBe(true);
    expect(isUnlinked(await failure(listLive()))).toBe(true);
  });

  it('켜져 있는 것을 읽는다', async () => {
    const row = { id: 'abc', kind: 'trade', state: 'on', started_at: at(0), errors: [], ...REQUEST };
    const fetched = answer(200, { strategies: [row] });
    vi.stubGlobal('fetch', fetched);
    expect(await listLive()).toEqual([row]);
    expect(sent(fetched)[0]).toBe('/market/strategy/live');
  });

  it('결과는 after 뒤의 것만 묻고, 끌 때는 같은 주소에 DELETE 를 보낸다', async () => {
    const body = { id: 'abc', state: 'on', errors: [], next: 7, pending_orders: [], result: emptyResult() };
    const fetched = answer(200, body);
    vi.stubGlobal('fetch', fetched);
    expect((await readLive('abc', 4)).next).toBe(7);
    expect(sent(fetched)[0]).toBe('/market/strategy/live/abc?after=4');
    expect(sent(fetched)[1].method).toBeUndefined();

    const stopped = answer(200, { ...body, state: 'off' });
    vi.stubGlobal('fetch', stopped);
    expect((await stopLive('abc', 7)).state).toBe('off');
    expect(sent(stopped)[0]).toBe('/market/strategy/live/abc?after=7');
    expect(sent(stopped)[1].method).toBe('DELETE');
  });

  it('묻는 번호가 없으면(404) 서버가 다시 켜져 사라진 것으로 본다', async () => {
    vi.stubGlobal('fetch', answer(404, { detail: '없는 전략입니다. 서버가 다시 켜졌거나 다른 전략으로 바뀌었습니다.' }));
    expect(await failure(readLive('abc', 0))).toBeInstanceOf(LiveGone);
    expect(await failure(stopLive('abc', 0))).toBeInstanceOf(LiveGone);
  });

  it('그 밖의 실패는 서버가 적은 까닭을 그대로 알린다', async () => {
    vi.stubGlobal('fetch', answer(422, { detail: [{ msg: 'Value error, codes: 같은 종목이 두 번 들어 있습니다.' }] }));
    expect((await failure(startLive(REQUEST)) as Error).message).toBe('codes: 같은 종목이 두 번 들어 있습니다.');
  });
});

describe('새로 받은 결과 잇기', () => {
  it('선은 종목과 그 종목의 몇 번째 선인지로 찾아 점을 붙인다', () => {
    const held = result({ plots: [plot('A', '평균', 1), plot('A', '평균', 1), plot('B', '평균', 1)] });
    const fresh = result({ plots: [plot('B', '평균', 2), plot('A', '평균', 2), plot('A', '평균', 3), plot('C', '평균', 2)] });
    const values = mergeLive(held, fresh).plots.map((p) => [p.code, p.points.map((x) => x.value)]);
    expect(values).toEqual([['A', [1, 2]], ['A', [1, 3]], ['B', [1, 2]], ['C', [2]]]);
  });

  it('평가 금액은 같은 시각이 다시 오면 새 값으로 바꾸고, 새 시각은 뒤에 붙인다', () => {
    const held = result({ equity: [{ bar_close_time: at(1), value: 100 }, { bar_close_time: at(2), value: 110 }] });
    const fresh = result({ equity: [{ bar_close_time: at(2), value: 120 }, { bar_close_time: at(3), value: 130 }] });
    expect(mergeLive(held, fresh).equity).toEqual([
      { bar_close_time: at(1), value: 100 }, { bar_close_time: at(2), value: 120 }, { bar_close_time: at(3), value: 130 },
    ]);
  });

  it('수익률과 거래 횟수는 새 값으로 바꾼다. 새 값이 null 이어도 그렇다', () => {
    const merged = mergeLive(result({ return_pct: 1.5, trade_count: 2 }), result({ return_pct: null, trade_count: 3 }));
    expect([merged.return_pct, merged.trade_count]).toEqual([null, 3]);
  });

  it('나머지 목록은 받은 순서대로 뒤에 붙인다', () => {
    const fill = (minute: number) => ({ code: 'A', bar_close_time: at(minute), side: 'buy' as const, shares: 1, price: 100, reason: 'strategy' as const, profit: null, ordered_at: at(minute - 1), conditions: [] });
    const signal = (minute: number) => ({ code: 'A', bar_close_time: at(minute), name: '알림' });
    const marker = (minute: number) => ({ code: 'A', bar_close_time: at(minute), label: 'x', color: '', shape: '', price: null });
    const held = result({ fills: [fill(1)], signals: [signal(1)], markers: [marker(1)] });
    const fresh = result({ fills: [fill(2)], signals: [signal(2)], markers: [marker(2)], unfilled: [{ code: 'A', bar_close_time: at(3), side: 'buy', shares: 1, reason: 'end_of_data', ordered_at: at(2), conditions: [] }] });
    const merged = mergeLive(held, fresh);
    expect(merged.fills.map((f) => f.bar_close_time)).toEqual([at(1), at(2)]);
    expect(merged.signals.map((s) => s.bar_close_time)).toEqual([at(1), at(2)]);
    expect(merged.markers.map((m) => m.bar_close_time)).toEqual([at(1), at(2)]);
    expect(merged.unfilled).toHaveLength(1);
  });

  it('새로 생긴 것이 없는 답을 이어도 갖고 있던 것은 그대로다', () => {
    const held = result({ return_pct: 2, trade_count: 1, plots: [plot('A', '평균', 1)], equity: [{ bar_close_time: at(1), value: 100 }] });
    const merged = mergeLive(held, result({ return_pct: 2, trade_count: 1 }));
    expect(merged).toEqual(held);
    expect(held.plots[0]!.points).toHaveLength(1);
  });

  it('여러 번에 나눠 이어도 한 번에 받은 것과 같다', () => {
    const parts = [1, 2, 3, 4].map((n) => result({
      return_pct: n, trade_count: n, plots: [plot('A', '평균', n), plot('B', '평균', n)],
      equity: [{ bar_close_time: at(n), value: n }, { bar_close_time: at(n + 1), value: n }],
    }));
    const oneByOne = parts.reduce(mergeLive, emptyResult());
    const inTwo = mergeLive(parts.slice(0, 2).reduce(mergeLive, emptyResult()), parts.slice(2).reduce(mergeLive, emptyResult()));
    expect(inTwo).toEqual(oneByOne);
    expect(oneByOne.equity!.map((p) => p.value)).toEqual([1, 2, 3, 4, 4]);
  });
});

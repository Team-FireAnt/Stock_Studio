import { afterEach, describe, expect, it, vi } from 'vitest';
import { kstEpoch } from '../../format';
import { NOTES } from '../../state/relations';
import { bookThen, graphThen } from './then';

const at = (time: string) => kstEpoch('2026-12-24', time);
const answer = (body: unknown) =>
  vi.fn(async (_url: string) => new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } }));
const asked = (fetched: ReturnType<typeof answer>) => new URL(fetched.mock.calls[0]![0], 'http://test');

afterEach(() => vi.unstubAllGlobals());

describe('멈춘 봉의 호가', () => {
  const book = { time: '2026-12-24T10:14:58+09:00', asks: [[185_400, 30]], bids: [[185_300, 20]], total_ask: 300, total_bid: 200 };

  it('봉이 닫힌 시각을 at 으로 적어 /orderbook 에 묻는다', async () => {
    const fetched = answer({ book });
    vi.stubGlobal('fetch', fetched);
    const got = await bookThen('042700', at('10:15'));
    expect(asked(fetched).pathname).toBe('/market/orderbook');
    expect(Object.fromEntries(asked(fetched).searchParams)).toEqual({ code: '042700', at: '2026-12-24T10:15:00+09:00' });
    expect(got).toEqual({
      at: at('10:15'),
      book: { symbol: '042700', t: at('10:14') + 58, asks: [[185_400, 30]], bids: [[185_300, 20]], total_ask: 300, total_bid: 200, session: 'regular', price: null, base: null },
    });
  });
  it('정규장 밖의 호가는 그 시각으로 장 시작 전인지 마감 뒤인지 가른다', async () => {
    vi.stubGlobal('fetch', answer({ book: { ...book, time: '2026-12-24T08:30:00+09:00' } }));
    expect((await bookThen('042700', at('08:31'))).book!.session).toBe('pre');
    vi.stubGlobal('fetch', answer({ book: { ...book, time: '2026-12-24T17:00:00+09:00' } }));
    expect((await bookThen('042700', at('17:01'))).book!.session).toBe('after');
  });
  it('그 시각까지 받은 호가가 없으면 지어내지 않고 null 로 둔다', async () => {
    vi.stubGlobal('fetch', answer({ book: null }));
    expect(await bookThen('042700', at('10:15'))).toEqual({ at: at('10:15'), book: null });
  });
});

describe('멈춘 봉의 공급 관계', () => {
  it('봉이 닫힌 시각을 at 으로 적어 /relations 에 묻는다', async () => {
    const fetched = answer({
      center: '000660', nodes: [{ code: '000660', name: 'SK하이닉스' }, { code: '095610', name: '테스' }],
      edges: [{ from: '095610', to: '000660', kind: 'supplies', label: '반도체 제조장비', source: '공시', link: '', since: '2026-05-22' }],
    });
    vi.stubGlobal('fetch', fetched);
    const graph = await graphThen('000660', at('10:15'));
    expect(asked(fetched).pathname).toBe('/market/relations');
    expect(Object.fromEntries(asked(fetched).searchParams)).toEqual({ code: '000660', at: '2026-12-24T10:15:00+09:00' });
    expect(graph).toMatchObject({ center: '000660', at: at('10:15'), note: NOTES.found });
    expect(graph.edges.map((e) => [e.from, e.to, e.label])).toEqual([['095610', '000660', '반도체 제조장비']]);
  });
  it('모르는 종목이거나 데이터가 시작되기 전이면 없다고 하지 않고 모른다고 적는다', async () => {
    vi.stubGlobal('fetch', answer({ center: '000660', nodes: [], edges: null }));
    expect((await graphThen('000660', at('10:15'))).note).toBe(NOTES.unknown);
  });
});

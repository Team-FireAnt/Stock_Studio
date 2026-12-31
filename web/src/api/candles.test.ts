import { afterEach, describe, expect, it, vi } from 'vitest';
import { barOf, candlesOf, fetchCandles, intervalOf, type TeamCandle } from './candles';

const at = (hm: string) => `2026-12-24T${hm}:00+09:00`;
const epoch = (hm: string) => Date.parse(at(hm)) / 1_000;
const two = (n: number) => String(n).padStart(2, '0');

/** 09:00 에 시작한 봉부터 1분봉 count 개. 종가는 100, 101, … */
const candles = (count: number): TeamCandle[] => Array.from({ length: count }, (_, i) => ({
  code: '042700', time: at(`09:${two(i)}`), bar_close_time: at(`09:${two(i + 1)}`), session: 'regular',
  open: 100 + i, high: 101 + i, low: 99 + i, close: 100 + i, volume: 10, traded_value: 1_000, prev_close: 98,
}));

describe('분봉(#57)', () => {
  it('시작한 시각과 끝난 시각을 둘 다 담는다', () => {
    expect(barOf(candles(1)[0]!)).toEqual([epoch('09:00'), 100, 101, 99, 100, 10, 1_000, epoch('09:01')]);
  });
});

describe('지난 봉(#88)', () => {
  it('봉 묶음으로 바꾸고, 전일 종가는 마지막 봉의 것을 쓴다', () => {
    const got = candlesOf({ candles: candles(2), more: true }, '042700', '1m');
    expect([got.symbol, got.tf, got.prev_close, got.more, got.base, got.bars.length]).toEqual(['042700', '1m', 98, true, null, 2]);
    expect(got.bars[1]![7]).toBe(epoch('09:02'));
    expect(candlesOf({ candles: [], more: false }, '042700', '1m').prev_close).toBeNull();
  });
});

describe('서버에 묻기', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('화면의 봉 길이를 서버의 것으로 바꾼다. 서버에 없는 길이는 null 이다', () => {
    expect(['1m', '5m', '60m', '1d'].map((tf) => intervalOf(tf as '1m'))).toEqual(['1m', '5m', '1h', '1d']);
    expect(intervalOf('3m')).toBeNull();
  });

  it('기준 시각은 한국 시각으로 적고, + 는 %2B 로 보낸다', async () => {
    const asked: string[] = [];
    vi.stubGlobal('fetch', (url: string) => {
      asked.push(url);
      return Promise.resolve(new Response(JSON.stringify({ candles: candles(1), more: false })));
    });
    const page = await fetchCandles({ code: '000660', interval: '1m', before: epoch('09:00') });
    expect(asked).toEqual(['/market/candles?code=000660&interval=1m&before=2026-12-24T09%3A00%3A00%2B09%3A00&count=600']);
    expect(page.candles).toHaveLength(1);
  });

  it('열쇠가 틀리면 무엇을 고칠지 말해 준다', async () => {
    vi.stubGlobal('fetch', () => Promise.resolve(new Response('{}', { status: 403 })));
    await expect(fetchCandles({ code: '000660', interval: '1m' })).rejects.toThrow('열쇠');
  });
});

import { afterEach, expect, it, vi } from 'vitest';
import { fetchStocks, searchStocks } from './stocks';

afterEach(() => vi.unstubAllGlobals());

const stock = {
  code: '000660', name: 'SK하이닉스', market: 'KOSPI', price: 101100, prev_close: 100000, change_pct: 1.1,
  volume: 2390000, traded_value: 2800000000000, time: '2026-12-24T15:30:00+09:00',
};

it('여러 종목을 한 번에 묻고, 목록으로 받는다', async () => {
  const asked: string[] = [];
  vi.stubGlobal('fetch', (url: string) => {
    asked.push(url);
    return Promise.resolve(new Response(JSON.stringify({ stocks: [stock] })));
  });
  expect(await fetchStocks(['000660', '042700'])).toEqual([stock]);
  expect(await searchStocks(' 하이닉 ')).toEqual([stock]);
  expect(asked).toEqual(['/market/stocks?codes=000660%2C042700', `/market/stocks?search=${encodeURIComponent('하이닉')}`]);
});

it('물을 것이 없으면 서버에 묻지 않는다', async () => {
  vi.stubGlobal('fetch', () => Promise.reject(new Error('묻지 않아야 한다')));
  expect(await fetchStocks([])).toEqual([]);
  expect(await searchStocks('  ')).toEqual([]);
});

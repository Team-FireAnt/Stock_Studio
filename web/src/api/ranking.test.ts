import { afterEach, expect, it, vi } from 'vitest';
import { isUnlinked } from './client';
import { fetchRanking, rankingOf, type TeamRanking } from './ranking';

const stock = (code: string, price: number, change_pct: number | null, traded_value: number) => ({
  rank: 0, code, name: code, market: 'KOSPI' as const, price, prev_close: 100, change_pct, volume: 10, traded_value,
  time: '2026-12-29T15:30:00+09:00',
});
const team: TeamRanking = {
  time: '2026-12-29T19:59:59+09:00',
  rows: [stock('가', 105, 5, 900), stock('나', 99, -1, 800), stock('다', 103, 3, 100), stock('라', 100, null, 50)],
};
const of = (search: string) => rankingOf(team, 'value', new URLSearchParams(search));

afterEach(() => vi.unstubAllGlobals());

it('서버의 순위를 화면의 모양으로 바꾸고, 주지 않는 값은 비워 둔다', () => {
  const { day, at, total, rows } = of('');
  expect([day, at, total]).toEqual(['2026-12-29', Date.parse(team.time!) / 1_000, 4]);
  expect(rows[0]).toMatchObject({ symbol: '가', rank: 1, price: 105, change: 5, value: 900, spark: [], reason: null, themes: [] });
});

it('등락률, 거래대금, 가격 조건은 화면에서 거르고 번호를 다시 매긴다', () => {
  expect(of('min_change=3').rows.map((r) => [r.rank, r.symbol])).toEqual([[1, '가'], [2, '다']]);
  expect(of('max_change=0').rows.map((r) => r.symbol)).toEqual(['나']);
  expect(of('min_value=800&max_price=100').rows.map((r) => r.symbol)).toEqual(['나']);
  expect(of('min_change=3').total).toBe(4);
});

it('달라는 수만큼만 준다', () => expect(of('limit=2').rows.map((r) => r.symbol)).toEqual(['가', '나']));

it('거래된 종목이 없으면 시각이 없다', () => {
  expect(rankingOf({ time: null, rows: [] }, 'value', new URLSearchParams())).toMatchObject({ day: '', at: null, rows: [] });
});

it('서버에 기준과 시장을 그 이름으로 묻고, 거를 때는 모두 받는다', async () => {
  const asked: string[] = [];
  vi.stubGlobal('fetch', vi.fn((url: string) => {
    asked.push(url);
    return Promise.resolve(new Response(JSON.stringify(team)));
  }));
  await fetchRanking('?sort=up&market=KOSDAQ&limit=100');
  await fetchRanking('?min_price=1000&limit=3000');
  expect(asked).toEqual([
    '/market/ranking?sort=up&market=KOSDAQ&count=100',
    '/market/ranking?sort=traded_value&count=3000',
  ]);
});

it('서버가 세지 않는 기준과 테마는 받을 곳이 없다', async () => {
  for (const search of ['?sort=surge', '?sort=volume_surge', '?sort=watch', '?theme=HBM'])
    await expect(fetchRanking(search)).rejects.toSatisfy(isUnlinked);
});

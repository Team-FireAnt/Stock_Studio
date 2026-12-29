import { afterEach, beforeEach, expect, it as test, vi } from 'vitest';
import type { BarTuple } from '../api/types';
import { kstEpoch } from '../format';
import { PeriodFeed } from './periodFeed';

// 주·월·년 봉은 시세 서버가 주지 않아 받을 곳이 없다(#88 은 1분~일봉). 받을 곳이 생기면 가짜 서버의 모양을 맞추고 다시 켠다
const it = test.skip;

/** 실시간 통로를 손으로 흔들기 위한 자리 */
const live = vi.hoisted(() => ({ channels: new Map<string, (d: { bar: unknown }) => void>(), reconnect: new Set<() => void>() }));
vi.mock('../api/live', () => ({
  listen: (ch: string, f: (d: { bar: unknown }) => void) => {
    live.channels.set(ch, f);
    return () => live.channels.delete(ch);
  },
  onReconnect: (f: () => void) => {
    live.reconnect.add(f);
    return () => live.reconnect.delete(f);
  },
}));

const open = (day: string) => kstEpoch(day, '09:00');
const day = (date: string, o: number, h: number, l: number, c: number, volume: number): BarTuple => [open(date), o, h, l, c, volume, c * volume];

/** 2026-12-21(월)이 든 주와 그 앞 주. 서버는 지금 보여 주는 날(shown)까지의 주봉과, 그날을 뺀 나머지(base)를 준다 */
let server: { days: BarTuple[]; asked: string[]; slow: number };
const weekOf = (t: number) => (t < open('2026-12-21') ? open('2026-12-14') : t < open('2026-12-28') ? open('2026-12-21') : open('2026-12-28'));
const joined = (days: BarTuple[]): BarTuple[] => [...new Set(days.map((d) => weekOf(d[0])))].map((start) => {
  const mine = days.filter((d) => weekOf(d[0]) === start);
  const total = (k: 5 | 6) => mine.reduce((sum, d) => sum + d[k], 0);
  return [start, mine[0]![1], Math.max(...mine.map((d) => d[2])), Math.min(...mine.map((d) => d[3])), mine.at(-1)![4], total(5), total(6)];
});
const push = (bar: BarTuple) => {
  server.days = [...server.days.filter((d) => d[0] !== bar[0]), bar];
  live.channels.get('candle:000660:1d')!({ bar });
};
const settle = () => vi.advanceTimersByTimeAsync(0);

beforeEach(() => {
  vi.useFakeTimers({ now: open('2026-12-23') * 1_000 });
  live.channels.clear();
  server = { days: [day('2026-12-18', 90, 99, 85, 95, 700), day('2026-12-21', 96, 120, 94, 110, 100), day('2026-12-22', 111, 115, 105, 106, 40)], asked: [], slow: 0 };
  vi.stubGlobal('fetch', async (path: string) => {
    server.asked.push(path);
    const now = joined(server.days);
    const before = joined(server.days.slice(0, -1));
    const base = before.at(-1)?.[0] === now.at(-1)![0] ? before.at(-1)! : null;
    if (server.slow) await new Promise((done) => setTimeout(done, server.slow));
    return new Response(JSON.stringify({ symbol: '000660', tf: '1w', prev_close: null, bars: now, more: false, base }));
  });
});
afterEach(() => vi.useRealTimers());

async function start() {
  const feed = new PeriodFeed('000660', '1w', 'all', null);
  feed.subscribe(() => {});
  await settle();
  return feed;
}
const last = (feed: PeriodFeed) => feed.get().bars.at(-1);

it('그날의 봉이 바뀔 때마다 마지막 주봉을 다시 만든다', async () => {
  const feed = await start();
  expect(last(feed)).toEqual([open('2026-12-21'), 96, 120, 94, 106, 140, 110 * 100 + 106 * 40]);
  expect(feed.get().prevClose).toBe(110); // 지난주의 95 가 아니라 월요일의 종가다
  push(day('2026-12-22', 111, 121, 105, 121, 50));
  await settle();
  // 시가는 월요일의 것, 고가는 화요일의 121, 저가는 월요일의 94, 종가는 화요일의 것이고 거래량은 100 + 50 이다
  expect(last(feed)).toEqual([open('2026-12-21'), 96, 121, 94, 121, 150, 110 * 100 + 121 * 50]);
  push(day('2026-12-22', 111, 121, 93, 93, 60));
  expect(last(feed)).toEqual([open('2026-12-21'), 96, 121, 93, 93, 160, 110 * 100 + 93 * 60]);
  expect(feed.get().bars).toHaveLength(2);
  expect(server.asked).toHaveLength(2); // 그날의 봉을 처음 들었을 때만 한 번 확인한다
  expect(server.asked[1]).toContain('count=10');
});

it('새 거래일이 되면 나머지를 다시 읽는다. 거래량이 어제보다 많아도 어제를 잃지 않는다', async () => {
  const feed = await start();
  push(day('2026-12-22', 111, 115, 105, 106, 41));
  await settle();
  push(day('2026-12-23', 107, 130, 107, 129, 500));
  expect(last(feed)![5]).toBe(141); // 나머지에 화요일이 빠져 있는 동안에는 더하지 않는다
  await settle();
  expect(last(feed)).toEqual([open('2026-12-21'), 96, 130, 94, 129, 641, 110 * 100 + 106 * 41 + 129 * 500]);
  push(day('2026-12-23', 107, 131, 107, 131, 510));
  expect(last(feed)!.slice(1, 6)).toEqual([96, 131, 94, 131, 651]);
  expect(feed.get().prevClose).toBe(106);
});

it('처음 읽은 뒤에 날이 바뀌고 나서야 봉을 들어도 옛 나머지에 더하지 않는다', async () => {
  const feed = await start(); // 장이 열리기 전이라 화요일까지의 주봉이다
  push(day('2026-12-23', 107, 130, 107, 129, 500));
  expect(last(feed)![5]).toBe(140);
  await settle();
  expect(last(feed)![5]).toBe(640);
});

it('묻고 답을 받는 사이에 날이 바뀌었으면 그 답의 나머지에 더하지 않는다', async () => {
  const feed = await start();
  server.slow = 500;
  push(day('2026-12-22', 111, 115, 105, 106, 41));
  await vi.advanceTimersByTimeAsync(100); // 화요일을 뺀 답이 오고 있다
  push(day('2026-12-23', 107, 130, 107, 129, 500));
  await vi.advanceTimersByTimeAsync(450);
  push(day('2026-12-23', 107, 130, 107, 129, 501));
  expect(last(feed)![5]).toBe(141);
  await vi.advanceTimersByTimeAsync(1_000);
  expect(last(feed)![5]).toBe(100 + 41 + 501);
});

it('새 주가 되면 봉이 하나 더 생기고 지난주의 봉은 그대로다', async () => {
  const feed = await start();
  push(day('2026-12-22', 111, 115, 105, 106, 41));
  await settle();
  const week = last(feed);
  push(day('2026-12-28', 108, 112, 100, 101, 9_000));
  await settle();
  expect(feed.get().bars.slice(-2)).toEqual([week, [open('2026-12-28'), 108, 112, 100, 101, 9_000, 101 * 9_000]]);
  push(day('2026-12-28', 108, 112, 99, 99, 9_100));
  expect(last(feed)!.slice(1, 6)).toEqual([108, 112, 99, 99, 9_100]);
  expect(feed.get().prevClose).toBe(106);
});

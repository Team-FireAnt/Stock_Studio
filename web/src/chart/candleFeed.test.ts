import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { BarTuple } from '../api/types';
import { kstEpoch } from '../format';
import { CandleFeed } from './candleFeed';

/** 실시간 통로를 손으로 흔들기 위한 자리 */
const live = vi.hoisted(() => ({ channels: new Map<string, (m: unknown) => void>(), reconnect: new Set<() => void>() }));
vi.mock('../api/live', () => ({
  onReconnect: (f: () => void) => {
    live.reconnect.add(f);
    return () => live.reconnect.delete(f);
  },
}));
vi.mock('../api/liveCandles', () => ({
  watchLive: (code: string, f: (m: unknown) => void) => {
    live.channels.set(code, f);
    return () => live.channels.delete(code);
  },
}));

const open = kstEpoch('2026-12-24', '09:00');
const bar = (i: number, close = 100 + i, volume = 10): BarTuple => [open + i * 60, 100, 200, 50, close, volume, 1, open + i * 60 + 60];
/** 시세 서버가 적는 시각 */
const iso = (t: number) => `${new Date((t + 9 * 3_600) * 1_000).toISOString().slice(0, 19)}+09:00`;
/** 시세 서버의 봉(#57) */
const candle = (b: BarTuple, prev: number) => ({
  code: '000660', time: iso(b[0]), bar_close_time: iso(b[7]!), session: 'regular',
  open: b[1], high: b[2], low: b[3], close: b[4], volume: b[5], traded_value: b[6], prev_close: prev,
});

let server: { bars: BarTuple[]; prev: number; down: boolean; asked: string[] };
const push = (b: BarTuple) => live.channels.get('000660')?.({ type: 'forming', candle: candle(b, server.prev), book: null });
const settle = () => vi.advanceTimersByTimeAsync(0);

beforeEach(() => {
  vi.useFakeTimers({ now: (open + 1_500 * 60) * 1_000 });
  live.channels.clear();
  live.reconnect.clear();
  server = { bars: Array.from({ length: 1_500 }, (_, i) => bar(i)), prev: 99, down: false, asked: [] };
  vi.stubGlobal('fetch', async (path: string) => {
    server.asked.push(path);
    if (server.down) return new Response(JSON.stringify({ detail: '시세를 읽지 못했어요.' }), { status: 503 });
    const q = new URL(path, 'http://x').searchParams;
    const before = q.get('before');
    const all = server.bars.filter((b) => b[0] < (before ? Date.parse(before) / 1_000 : Infinity));
    const bars = all.slice(-Number(q.get('count')));
    return new Response(JSON.stringify({ candles: bars.map((b) => candle(b, server.prev)), more: all.length > bars.length }));
  });
});
afterEach(() => vi.useRealTimers());

const start = async (feed = new CandleFeed('000660', '1m', 'regular', null)) => {
  const heard = vi.fn();
  const off = feed.subscribe(heard);
  await settle();
  return { feed, heard, off };
};

describe('읽기와 이어 붙이기', () => {
  it('첫 구간을 받을 때까지는 기다리는 중이고, 듣는 곳이 없으면 읽지 않는다', async () => {
    const feed = new CandleFeed('000660', '1m', 'regular', null);
    await settle();
    expect([feed.get().loading, server.asked.length]).toEqual([true, 0]);
    await start(feed);
    expect(feed.get()).toMatchObject({ loading: false, prevClose: 99, error: null });
    expect(feed.get().bars).toHaveLength(600);
  });

  it('옛 봉을 끝까지 이어 붙이고, 더 없으면 묻지 않는다', async () => {
    const { feed } = await start();
    for (let i = 0; i < 5; i++) {
      feed.loadOlder();
      feed.loadOlder(); // 읽는 중에는 한 번만
      await settle();
    }
    expect(feed.get().bars).toEqual(server.bars);
    expect(server.asked).toHaveLength(3);
  });
});

describe('실시간', () => {
  it('마지막 봉은 바꾸고 새 봉은 붙인다. 늦게 온 옛 값은 버린다', async () => {
    const { feed } = await start();
    push(bar(1_499, 777, 20));
    expect(feed.get().bars.at(-1)![4]).toBe(777);
    push(bar(1_499, 1, 5));
    expect(feed.get().bars.at(-1)![4]).toBe(777);
    push(bar(1_500));
    expect(feed.get().bars).toHaveLength(601);
  });

  it('새 봉이 생기면 조금 뒤 최근 봉을 다시 읽어 끝난 봉을 확인한다', async () => {
    const { feed } = await start();
    server.bars = [...server.bars.slice(0, -1), bar(1_499, 555, 30), bar(1_500)];
    push(bar(1_500));
    push(bar(1_500, 1_601, 11));
    expect(server.asked).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(3_000);
    expect(server.asked).toHaveLength(2);
    expect(server.asked[1]).toContain('count=10');
    expect(feed.get().bars.slice(-2).map((b) => b[4])).toEqual([555, 1_601]);
  });

  it('첫 구간보다 먼저 온 봉은 보여 주지 않고 합쳐 둔다', async () => {
    const feed = new CandleFeed('000660', '1m', 'regular', null);
    feed.subscribe(() => {});
    push(bar(1_499, 888, 50));
    expect(feed.get()).toMatchObject({ loading: true, bars: [] });
    await settle();
    expect(feed.get().bars).toHaveLength(600);
    expect(feed.get().bars.at(-1)![4]).toBe(888);
  });

  it('날이 바뀌면 어제의 전일 종가를 쓰지 않는다', async () => {
    const { feed } = await start();
    const tomorrow = bar(2 * 24 * 60);
    push(tomorrow);
    expect(feed.get().prevClose).toBeNull();
    server.bars = [...server.bars, tomorrow];
    server.prev = 1_599;
    await vi.advanceTimersByTimeAsync(3_000);
    expect(feed.get().prevClose).toBe(1_599);
  });

  it('끊겼다 이어지면 그 사이에 빠진 봉을 채운다', async () => {
    const { feed } = await start();
    server.bars = Array.from({ length: 1_800 }, (_, i) => bar(i));
    live.reconnect.forEach((f) => f());
    await settle();
    expect(feed.get().bars.map((b) => b[0])).toEqual(server.bars.slice(900).map((b) => b[0]));
  });

  it('오래 끊겨 구간이 이어지지 않으면 새로 읽은 구간만 남기고, 옛 봉은 다시 이어 붙일 수 있다', async () => {
    const { feed } = await start();
    server.bars = Array.from({ length: 5_000 }, (_, i) => bar(i));
    push(bar(4_999)); // 새 봉이 다시 읽은 구간보다 먼저 와도 마찬가지다
    live.reconnect.forEach((f) => f());
    await settle();
    expect(feed.get().bars.map((b) => b[0])).toEqual(server.bars.slice(4_400).map((b) => b[0]));
    feed.loadOlder();
    await settle();
    expect(feed.get().bars.map((b) => b[0])).toEqual(server.bars.slice(3_800).map((b) => b[0]));
  });

  it('노트북을 덮었다 열어 연결은 그대로인데 봉이 많이 빠졌으면, 새 봉이 온 뒤 넉넉히 다시 읽어 채운다', async () => {
    const { feed } = await start();
    server.bars = Array.from({ length: 1_545 }, (_, i) => bar(i));
    push(bar(1_544));
    await vi.advanceTimersByTimeAsync(3_000);
    expect(feed.get().bars.map((b) => b[0])).toEqual(server.bars.slice(900).map((b) => b[0]));
  });

  it('옛 봉을 읽는 사이에 앞의 봉을 버렸으면, 늦게 온 옛 봉은 이어지지 않으므로 붙이지 않는다', async () => {
    const { feed } = await start();
    server.bars = Array.from({ length: 5_000 }, (_, i) => bar(i));
    live.reconnect.forEach((f) => f());
    feed.loadOlder();
    await settle();
    expect(feed.get().bars.map((b) => b[0])).toEqual(server.bars.slice(4_400).map((b) => b[0]));
  });
});

describe('실패', () => {
  it('첫 읽기가 실패하면 서버의 문장을 알리고, 다시 시도하면 읽는다', async () => {
    server.down = true;
    const { feed } = await start();
    expect(feed.get()).toMatchObject({ loading: false, bars: [], error: { message: '시세를 읽지 못했어요.', status: 503 } });
    server.down = false;
    feed.reload();
    expect(feed.get()).toMatchObject({ loading: true, error: null });
    await settle();
    expect(feed.get().bars).toHaveLength(600);
  });

  it('보던 중에 실패하면 봉은 그대로 두고, 옛 봉도 나중에 다시 부를 수 있다', async () => {
    const { feed } = await start();
    server.down = true;
    feed.loadOlder();
    await settle();
    expect(feed.get().bars).toHaveLength(600);
    expect(feed.get().error?.message).toBe('시세를 읽지 못했어요.');
    push(bar(1_499, 777, 20)); // 실시간 봉이 와도 실패했다는 말은 남는다
    expect(feed.get().error).not.toBeNull();
    server.down = false;
    feed.loadOlder();
    await settle();
    expect(feed.get()).toMatchObject({ error: null });
    expect(feed.get().bars).toHaveLength(1_200);
  });

  it('다시 이어지자마자 읽다 실패하면, 듣는 동안은 스스로 다시 읽어 빠진 봉을 채우고 실패했다는 말을 거둔다', async () => {
    const { feed, off } = await start();
    server.bars = Array.from({ length: 1_520 }, (_, i) => bar(i));
    server.down = true;
    live.reconnect.forEach((f) => f());
    await vi.advanceTimersByTimeAsync(12_000);
    expect(server.asked).toHaveLength(4); // 처음, 이어졌을 때, 5초와 10초 뒤
    expect(feed.get()).toMatchObject({ loading: false, error: { status: 503 } });
    server.down = false;
    await vi.advanceTimersByTimeAsync(5_000);
    expect(feed.get().error).toBeNull();
    expect(feed.get().bars).toEqual(server.bars.slice(900));

    server.down = true;
    live.reconnect.forEach((f) => f());
    off();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(server.asked).toHaveLength(6); // 화면을 떠나면 더 묻지 않는다
  });
});

describe('멈춘 시각과 다른 시장', () => {
  it('until 을 주면 그 앞만 읽고 실시간을 듣지 않는다', async () => {
    const until = open + 700 * 60;
    const { feed } = await start(new CandleFeed('000660', '1m', 'regular', until));
    expect(feed.get().bars.at(-1)![0]).toBe(until - 60);
    expect([live.channels.size, live.reconnect.size]).toEqual([0, 0]);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(server.asked).toHaveLength(1);
    feed.cover(Date.now() / 1_000 + 5); // 마지막으로 읽은 뒤의 시각을 보려 할 때만 다시 읽는다
    feed.cover(until);
    await settle();
    expect(server.asked).toHaveLength(2);
  });

  it.each([['regular', 600], ['all', 601]] as const)('%s 차트에 장 마감 뒤의 봉이 오면 봉이 %i개다', async (hours, count) => {
    const { feed } = await start(new CandleFeed('000660', '1m', hours, null));
    push(bar(1_860)); // 다음 날 16:00
    expect(feed.get().bars).toHaveLength(count);
  });
});

it('아무도 듣지 않으면 잠시 뒤 끊고, 다시 들으면 이어서 읽는다', async () => {
  const { feed, off } = await start();
  off();
  const back = feed.subscribe(() => {}); // 화면을 옮기며 곧바로 다시 듣는다
  await vi.advanceTimersByTimeAsync(2_000);
  expect([feed.idle, live.channels.size, server.asked.length]).toEqual([false, 1, 1]);
  back();
  await vi.advanceTimersByTimeAsync(2_000);
  expect([feed.idle, live.channels.size, live.reconnect.size, vi.getTimerCount()]).toEqual([true, 0, 0, 0]);
  expect(feed.get().bars).toHaveLength(600);
  await start(feed);
  expect(server.asked).toHaveLength(2);
});

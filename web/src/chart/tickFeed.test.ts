import { afterEach, beforeEach, describe, expect, it as test, vi } from 'vitest';
import type { BarTuple, Epoch } from '../api/types';
import { kstEpoch } from '../format';
import { TickFeed } from './tickFeed';

// 틱(체결)은 시세 서버가 주지 않아 받을 곳이 없다. 받을 곳이 생기면 가짜 서버의 모양을 맞추고 다시 켠다
const it = test.skip;

/** 실시간 통로를 손으로 흔들기 위한 자리 */
const live = vi.hoisted(() => ({ channels: new Map<string, (d: unknown) => void>(), reconnect: new Set<() => void>() }));
vi.mock('../api/live', () => ({
  listen: (ch: string, f: (d: unknown) => void) => {
    live.channels.set(ch, f);
    return () => live.channels.delete(ch);
  },
  onReconnect: (f: () => void) => {
    live.reconnect.add(f);
    return () => live.reconnect.delete(f);
  },
}));

/** 거래소에서 체결된 순서가 번호(no)다. 번호를 가격으로 써서 봉이 어느 체결인지 알아본다. */
interface Trade { no: number; t: Epoch }
const open = kstEpoch('2026-12-24', '09:00');

let server: { trades: Trade[]; down: boolean; slow: number; asked: { count: number; before: number | null }[]; answering: number; together: number };

/** 서버가 하는 대로: 같은 초의 체결은 체결된 순서대로 만분의 1초씩 뒤로 적는다 */
function all(): BarTuple[] {
  let nth = 0;
  return server.trades.toSorted((a, b) => a.t - b.t || a.no - b.no).map(({ no, t }, i, list) => {
    nth = i && list[i - 1]!.t === t ? nth + 1 : 0;
    return [Math.round((t + nth / 10_000) * 10_000) / 10_000, no, no, no, no, 1, no];
  });
}

/** 새로 저장하고, 서버처럼 새 체결부터 1,000건까지 알린다. told 가 false 면 알리지 못한 것이다 */
function store(trades: Trade[], told = true) {
  server.trades.push(...trades);
  const message = trades.toSorted((a, b) => b.no - a.no).slice(0, 1_000);
  if (told && message.length) live.channels.get('trades:000660')?.(message.map(({ t, no }) => ({ t, price: no, volume: 1, side: 'buy', change_pct: null })));
}

let made = 0;
/** open 의 second 초 뒤에 체결된 count 건 */
const trades = (second: number, count: number): Trade[] => Array.from({ length: count }, () => ({ no: ++made, t: open + second }));
const wait = (ms: number) => vi.advanceTimersByTimeAsync(ms);

beforeEach(() => {
  vi.useFakeTimers({ now: open * 1_000 });
  live.channels.clear();
  live.reconnect.clear();
  made = 0;
  server = { trades: [], down: false, slow: 0, asked: [], answering: 0, together: 0 };
  for (let s = 0; s < 500; s++) server.trades.push(...trades(s, 3)); // 1초에 세 건씩 500초
  vi.stubGlobal('fetch', async (path: string) => {
    const q = new URL(path, 'http://x').searchParams;
    const before = q.get('before');
    const count = Number(q.get('count'));
    server.asked.push({ count, before: before === null ? null : Number(before) });
    if (server.down) return new Response(JSON.stringify({ detail: '시세를 읽지 못했어요.' }), { status: 503 });
    const found = all().filter((b) => b[0] < Number(before ?? Infinity));
    server.together = Math.max(server.together, ++server.answering);
    if (server.slow) await new Promise((done) => setTimeout(done, server.slow));
    server.answering--;
    const bars = found.slice(-count);
    return new Response(JSON.stringify({ symbol: '000660', tf: 'tick', prev_close: 99, bars, more: found.length > bars.length, base: null }));
  });
});
afterEach(() => vi.useRealTimers());

async function start() {
  const feed = new TickFeed('000660', 'tick', 'all', null);
  feed.subscribe(() => {});
  await wait(0);
  return feed;
}
/** 갖고 있는 체결이 서버의 마지막 체결까지 하나도 빠지거나 겹치지 않고 순서대로인지 */
function expectWhole(feed: TickFeed, atLeast: number) {
  const { bars } = feed.get();
  expect(bars.length).toBeGreaterThanOrEqual(atLeast);
  expect(bars).toEqual(all().slice(-bars.length));
}

describe('읽기', () => {
  it('최근 체결부터 읽고, 왼쪽으로 가면 첫 체결까지 이어 붙인다', async () => {
    const feed = await start();
    expect(feed.get()).toMatchObject({ loading: false, prevClose: 99, error: null });
    expectWhole(feed, 600);
    for (let i = 0; i < 4; i++) {
      feed.loadOlder();
      await wait(0);
    }
    expect(feed.get().bars).toEqual(all());
  });
  it('체결이 하나도 없으면 빈 목록이고, 첫 체결이 오면 읽는다', async () => {
    server.trades = [];
    const feed = await start();
    expect(feed.get()).toMatchObject({ loading: false, bars: [] });
    store(trades(500, 2));
    await wait(1_000);
    expectWhole(feed, 2);
  });
});

describe('새 체결', () => {
  it('같은 초의 체결이 나누어 도착해도 빠지거나 겹치지 않는다', async () => {
    const feed = await start();
    for (const count of [7, 30, 1, 12]) {
      store(trades(500, count));
      await wait(1_000);
      expectWhole(feed, 600);
    }
    expect(feed.get().bars.at(-1)![0]).toBeCloseTo(open + 500 + 49 / 10_000, 4); // 한 초에 50건
  });

  it('1초에 한 번까지만, 달라진 만큼만 다시 읽는다', async () => {
    const feed = await start();
    await wait(5_000);
    for (let i = 0; i < 10; i++) {
      store(trades(505 + i / 10, 0).concat(trades(505, 3)));
      await wait(100);
    }
    await wait(1_000);
    expect(server.asked).toHaveLength(3); // 처음, 첫 소식 바로 뒤, 그 1초 뒤
    expect(server.asked[1]!.count).toBeLessThan(100);
    expectWhole(feed, 630);
  });

  it('늦게 저장된 체결이 앞의 초에 끼어들면 그 초부터 다시 읽는다', async () => {
    const feed = await start();
    const late = { no: 1_200.5, t: open + 400 }; // 400초의 두 번째와 세 번째 사이
    server.trades.filter((t) => t.t === open + 400).forEach((t, i) => (t.no = 1_200 + i * 0.4));
    store([late]);
    await wait(1_000);
    expectWhole(feed, 601);
    expect(feed.get().bars.filter((b) => Math.floor(b[0]) === open + 400).map((b) => b[1])).toEqual([1_200, 1_200.4, 1_200.5, 1_200.8]);
  });

  it('갖고 있는 것보다 앞의 체결이 늦게 저장된 것은 다시 읽지 않고, 왼쪽으로 가면 함께 온다', async () => {
    const feed = await start();
    store([{ no: 30.5, t: open + 10 }]);
    await wait(1_000);
    expect(server.asked).toHaveLength(1);
    for (let i = 0; i < 4; i++) {
      feed.loadOlder();
      await wait(0);
    }
    expect(feed.get().bars).toEqual(all());
  });

  it('한꺼번에 많이 저장되어 서버가 다 알려 주지 못해도 빠지지 않는다', async () => {
    const feed = await start();
    for (let s = 500; s < 520; s++) {
      store(trades(s, 200));
      await wait(1_000);
    }
    // 505초에 끼어드는 체결 100건과 새 체결 1,000건. 새것부터 1,000건만 알려 준다
    const prior = server.trades.find((t) => t.t === open + 505)!;
    store([...Array.from({ length: 100 }, (_, i) => ({ no: prior.no + (i + 1) / 1_000, t: open + 505 })), ...trades(521, 1_000)]);
    await wait(1_000);
    expectWhole(feed, 600 + 4_000 + 1_100);
  });

  it('답이 늦어도 겹쳐 읽지 않고, 읽는 사이에 온 것은 끝난 뒤에 읽는다', async () => {
    const feed = await start();
    await wait(2_000);
    server.slow = 3_000;
    store(trades(502, 5));
    await wait(500);
    store(trades(503, 5));
    store(trades(504, 5));
    await wait(1_000);
    expect(server.asked).toHaveLength(2);
    await wait(2_000); // 첫 답이 왔다. 읽기 시작한 지 1초가 지났으므로 바로 다시 읽는다
    expect(server.asked).toHaveLength(3);
    live.reconnect.forEach((f) => f()); // 끊겼다 이어져도 읽던 것이 끝난 뒤에 읽는다
    await wait(3_000);
    expectWhole(feed, 615);
    await wait(3_000);
    expect([server.asked.length, server.together]).toEqual([4, 1]);
  });
});

describe('끊겼을 때', () => {
  it('그사이의 체결이 한 번에 읽는 것보다 많아도 거슬러 읽어 잇는다', async () => {
    const feed = await start();
    for (let s = 500; s < 1_000; s++) store(trades(s, 7), false);
    live.reconnect.forEach((f) => f());
    await wait(0);
    expectWhole(feed, 600 + 3_500);
    expect(server.asked.slice(1).map((a) => a.count)).toEqual([650, 2_000, 2_000]);
  });

  it('너무 오래 끊겼으면 새로 읽은 것만 남기고, 옛 체결은 왼쪽으로 가면 다시 읽는다', async () => {
    const feed = await start();
    for (let s = 500; s < 2_000; s++) store(trades(s, 6), false);
    live.reconnect.forEach((f) => f());
    await wait(0);
    expectWhole(feed, 4_000);
    expect(feed.get().bars.length).toBeLessThan(9_000);
    const before = feed.get().bars.length;
    feed.loadOlder();
    await wait(0);
    expectWhole(feed, before + 600);
  });

  it('읽지 못했으면 5초마다 다시 해 보고, 그때 못 읽은 것까지 읽는다', async () => {
    const feed = await start();
    server.down = true;
    store([{ no: 1_300.5, t: open + 433 }]);
    await wait(1_000);
    expect(feed.get().error?.message).toBe('시세를 읽지 못했어요.');
    expect(feed.get().bars).toHaveLength(600);
    store(trades(510, 1)); // 그사이에 온 체결이 더 자주 묻게 하지 않는다
    const asked = server.asked.length;
    await wait(5_000);
    expect(server.asked).toHaveLength(asked + 1);
    server.down = false;
    await wait(5_000); // 체결이 더 오지 않아도 된다
    expect(feed.get().error).toBeNull();
    expectWhole(feed, 602);
  });

  it('아무도 듣지 않으면 멈추고, 다시 들으면 그사이의 것까지 읽는다', async () => {
    const feed = new TickFeed('000660', 'tick', 'all', null);
    const off = feed.subscribe(() => {});
    await wait(0);
    store(trades(500, 3));
    off();
    await wait(3_000);
    expect([feed.idle, live.channels.size, vi.getTimerCount()]).toEqual([true, 0, 0]);
    store(trades(501, 300), false);
    feed.subscribe(() => {});
    await wait(0);
    expectWhole(feed, 903);
  });
});

it('종일 켜 두면 오래된 체결을 덜어 내고, 왼쪽으로 가면 다시 읽는다. 일부러 더 읽은 것은 덜어 내지 않는다', async () => {
  const feed = await start();
  for (let s = 500; s < 512; s++) {
    store(trades(s, 1_900));
    await wait(1_000);
  }
  await wait(1_000);
  const { length } = feed.get().bars;
  expect(length).toBeGreaterThanOrEqual(20_000);
  expect(length).toBeLessThanOrEqual(22_000);
  expectWhole(feed, 20_000);
  for (let i = 0; i < 6; i++) {
    feed.loadOlder();
    await wait(0);
  }
  store(trades(520, 5));
  await wait(1_000);
  expect(feed.get().bars.length).toBeGreaterThanOrEqual(length);
  expectWhole(feed, length);
});

it('무엇이 어떻게 섞여 와도 끝에는 서버의 체결과 똑같다', async () => {
  let seed = 7;
  const random = (n: number) => (seed = (seed * 1_103_515_245 + 12_345) % 2_147_483_648) % n;
  const feed = await start();
  for (let s = 500; s < 900; s++) {
    const fresh = trades(s, random(5) ? random(9) : random(60));
    // 다섯 번에 한 번은 앞의 90초 안의 체결이 늦게 저장된다. 그 초의 마지막 체결 바로 뒤에 놓는다
    const second = open + s - 1 - random(90);
    const prior = server.trades.findLast((t) => t.t === second);
    if (prior && !random(5)) fresh.push({ no: prior.no + (random(900) + 1) / 1_000, t: second });
    server.slow = random(4) ? random(40) : random(2_500);
    server.down = !random(12);
    const lost = !random(10); // 이 소식은 연결이 끊겨 듣지 못했다
    store(fresh, !lost);
    if (lost) live.reconnect.forEach((f) => f());
    if (!random(25)) feed.loadOlder();
    await wait(random(1_600));
  }
  server.down = false;
  server.slow = 0;
  live.reconnect.forEach((f) => f());
  await wait(10_000);
  expectWhole(feed, 2_000);
});

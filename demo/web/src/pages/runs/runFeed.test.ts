import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { BarTuple, Drawings, Order, Run, RunPatch } from '../../api/types';
import { kstEpoch } from '../../format';
import { withGrowing } from './merge';
import { RunFeed } from './runFeed';

const live = vi.hoisted(() => ({
  handler: null as ((p: unknown) => void) | null,
  sub: () => {},
  reconnect: new Set<() => void>(),
}));
vi.mock('../../api/live', () => ({
  listen: (_: string, f: (p: unknown) => void) => {
    live.handler = f;
    live.sub();
    return () => void (live.handler = null);
  },
  onReconnect: (f: () => void) => {
    live.reconnect.add(f);
    return () => live.reconnect.delete(f);
  },
}));

const OPEN = kstEpoch('2026-12-23', '09:00');

/**
 * 진짜 서버(engine/runs.py)처럼, 지난번에 보낸 뒤 바뀐 것만 보내는 가짜 실행.
 * 화면의 합치기와는 다른 방법으로 짰다. 여기서는 전체를 고치고, 보낼 것은 따로 적어 둔다.
 */
class FakeRun {
  run!: Run;
  private news!: Partial<RunPatch> & { drawings?: Drawings };
  private sentBars: Record<string, Map<number, BarTuple>> = {};
  /** 지나온 순간마다의 전체 모습 */
  readonly past = new Set<string>();

  constructor(private readonly random: () => number) {
    this.restart(OPEN + 1_200);
  }

  private restart(clock: number) {
    const none = (): Drawings => ({ interval: 1, plots: [], hlines: [], highlights: [], marks: [] });
    this.run = {
      id: 7, strategy_id: 4, name: '가짜', mode: 'replay', status: 'running', status_note: '',
      day: '2026-12-23', start: '09:00',
      clock: OPEN, speed: 300, started: 0, source: '', symbols: [], watches: [], lights: [],
      met: null, orders: [], events: [], trades: [], drawings: none(), market_pct: { KOSPI: null, KOSDAQ: null }, market: [],
      account: {
        initial: 0, cash: 0, value: 0, equity: 0, pnl: 0, pnl_pct: 0,
        day_pnl: 0, day_pnl_pct: 0, day_buy: 0, positions: [],
      },
    };
    this.news = {};
    this.sentBars = {};
    while (this.run.clock < clock) this.advance(60);
  }

  /** 하루 안에서는 언제 다시 돌려도 같은 봉이 나온다. 거래량은 봉이 끝날 때까지 자란다. */
  bars(symbol: string, clock = this.run.clock): BarTuple[] {
    const out: BarTuple[] = [];
    for (let t = OPEN; t < clock; t += 60) {
      const volume = Math.min(60, clock - t) + symbol.length;
      out.push([t, 100, 100 + (t % 7), 90, 100 + ((t / 60) % 5), volume, 1]);
    }
    return out;
  }

  /** REST 로 읽는 봉. 그 시각까지 끝난 것만 준다 */
  history = (symbol: string, at: number) => this.bars(symbol, at).filter((b) => b[0] + 60 <= at);

  advance(seconds: number) {
    const { run, news } = this;
    run.clock += seconds;
    const [t, seq, minute] = [run.clock, run.events.length + 1, Math.floor(run.clock / 60) * 60];
    const say = (order_id: number | null) => {
      const event = {
        seq: run.events.length + 1, t, kind: 'order', symbol: 'B', text: `${seq}`, level: 'info', order_id,
      } as const;
      run.events.push(event);
      (news.events ??= []).push(event);
    };
    const touch = (o: Order) => {
      news.orders = [...(news.orders ?? []).filter((x) => x.id !== o.id), o];
    };
    if (this.random() < 0.08) {
      const id = run.orders.length + 1;
      const o = { id, t, symbol: 'B', side: 'buy', status: 'open', filled: 0, quantity: 9 } as Order;
      run.orders.push(o);
      touch(o);
      say(o.id);
    }
    for (const o of run.orders) {
      if (o.status !== 'open' || this.random() < 0.5) continue;
      o.filled += 3;
      if (o.filled === 9) o.status = 'filled';
      touch(o);
      say(o.id);
    }
    if (this.random() < 0.1) {
      const trade = { no: run.trades.length + 1, sell_t: t } as Run['trades'][number];
      run.trades.push(trade);
      (news.trades ??= []).push(trade);
    }
    this.draw(minute);
    run.lights = news.lights = [{ id: 'w1', state: this.random() < 0.5, value: `${t}`, since: t, members: [] }];
    run.account = news.account = { ...run.account, cash: t };
    // 분이 끝나고 2초 뒤에 그 분의 코스피를 안다
    const ended = Math.floor((t - 2) / 60) * 60;
    if (ended > OPEN) {
      run.market_pct = news.market_pct = { KOSPI: ((ended / 60) % 7) / 10, KOSDAQ: null };
      if (run.market.at(-1)?.[0] !== ended) run.market.push([ended, run.market_pct.KOSPI!]);
    }
    this.past.add(JSON.stringify(run));
  }

  private draw(t: number) {
    const fresh = (this.news.drawings ??= { interval: 1, plots: [], hlines: [], highlights: [], marks: [] });
    const plot = { id: 'p', symbol: 'B', name: 'p', color: 'red', line: 1 };
    const band = { id: 'h', symbol: 'A', name: 'h', color: 'red', line: 1 };
    for (const d of [this.run.drawings, fresh]) {
      if (!d.plots.length) d.plots.push({ ...plot, pane: 'price', unit: 'price', points: [] });
      const { points } = d.plots[0]!;
      if (points.at(-1)?.[0] !== t) points.push([t, t % 100]);
    }
    if (Math.floor(t / 300) % 2) return;
    const start = Math.floor(t / 300) * 300;
    for (const d of [this.run.drawings, fresh]) {
      if (!d.highlights.length) d.highlights.push({ ...band, ranges: [] });
      const { ranges } = d.highlights[0]!;
      const last = ranges.at(-1);
      if (last?.[0] === start) last[1] = t;
      else ranges.push([start, t]);
    }
  }

  patch(): RunPatch {
    const { clock, status, status_note, speed } = this.run;
    const bars = ['A', 'BB'].flatMap((symbol) => {
      const sent = this.sentBars[symbol] ?? new Map<number, BarTuple>();
      const from = Math.floor(Math.min(clock, ...sent.keys()) / 60) * 60;
      const now = this.bars(symbol).filter((b) => b[0] >= from);
      if (now.length) this.sentBars[symbol] = new Map(now.slice(-2).map((b) => [b[0], b]));
      return now.filter((b) => sent.get(b[0])?.[5] !== b[5]).map((bar) => ({ symbol, bar }));
    });
    const out = structuredClone({ clock, status, status_note, speed, ...(bars.length ? { bars } : {}), ...this.news });
    this.news = {};
    return out;
  }

  seek(clock: number): RunPatch {
    this.restart(clock);
    return { ...this.patch(), reload: true };
  }
}

/** 씨앗이 같으면 언제나 같은 순서로 나오는 난수 */
function seeded(seed: number) {
  let s = seed + 1;
  return () => (s = (s * 48_271) % 2_147_483_647) / 2_147_483_647;
}

beforeEach(() => {
  vi.useFakeTimers();
  live.reconnect.clear();
});
afterEach(() => vi.useRealTimers());

describe('어떤 순서로 도착해도 서버와 같아진다', () => {
  it.each(Array.from({ length: 80 }, (_, i) => i))('네트워크 %i', async (seed) => {
    const random = seeded(seed * 7_919);
    const late = (most: number) => Math.floor(random() * most);
    const server = new FakeRun(random);
    const alone = seed % 2 === 0; // 같은 실행을 보는 화면이 또 있으면, 우리가 구독하기 전에도 조각이 나간다
    let subscribed = false;
    let arrival = 0;
    let line = 0; // 연결이 바뀌면 앞 연결의 것은 오지 않는다
    let rewinding = 0; // 되감았다는 조각이 아직 오는 중. 읽은 것이 먼저 닿으면 그 앞의 조각과 잠깐 섞일 수 있다

    const publish = (make: () => RunPatch) => {
      if (!subscribed && alone) return;
      const patch = make();
      if (!subscribed) return;
      const mine = line;
      arrival = Math.max(arrival, Date.now() + late(120)); // 소켓은 순서를 지킨다
      if (patch.reload) rewinding++;
      setTimeout(() => {
        if (patch.reload) rewinding--;
        if (mine === line) live.handler?.(patch);
      }, arrival - Date.now());
    };
    const subscribe = () => {
      const mine = line;
      setTimeout(() => mine === line && (subscribed = true), late(150));
    };
    live.sub = subscribe;
    vi.stubGlobal('fetch', (_: string, { signal }: RequestInit) =>
      new Promise<Response>((ok, fail) => {
        signal?.addEventListener('abort', () => fail(signal.reason as Error));
        setTimeout(() => {
          publish(() => server.patch()); // 전부 읽어 가기 전에, 보고 있던 화면에 바뀐 것을 보낸다
          const body = JSON.stringify(server.run);
          setTimeout(() => ok(new Response(body)), late(150));
        }, late(150));
      }));

    const feed = new RunFeed(7);
    feed.subscribe(() => {
      const { run, growing } = feed.get().view!;
      // 화면에 보이는 봉은 어느 순간에도 전략의 시각을 넘지 않는다
      for (const symbol of ['A', 'BB']) {
        const last = withGrowing(server.history(symbol, run.clock), growing[symbol]).at(-1)!;
        expect(last[0]).toBeLessThan(run.clock);
      }
      // 언제나 서버가 지나온 어느 한 순간의 모습이다
      if (alone && !rewinding) expect(server.past.has(JSON.stringify(run))).toBe(true);
    });
    for (let i = 0; i < 80; i++) {
      await vi.advanceTimersByTimeAsync(100);
      const dice = i < 60 ? random() : 1;
      if (dice < 0.05) publish(() => server.seek(OPEN + 60 * (1 + late(200)) + late(60)));
      else if (dice < 0.1) {
        subscribed = false;
        line++;
        setTimeout(() => {
          subscribe();
          live.reconnect.forEach((f) => f());
        }, late(400));
      } else {
        server.advance(1 + late(90));
        publish(() => server.patch());
      }
    }
    await vi.advanceTimersByTimeAsync(2_000);

    const { run, growing } = feed.get().view!;
    expect(run).toEqual(server.run);
    for (const symbol of ['A', 'BB']) {
      expect(withGrowing(server.history(symbol, run.clock), growing[symbol])).toEqual(server.bars(symbol));
    }
  });
});

it('읽지 못하면 까닭을 알리고 보던 것은 그대로 둔다. 다시 이어지면 이어서 본다', async () => {
  const server = new FakeRun(seeded(5));
  let down = true;
  live.sub = () => {};
  const refusal = JSON.stringify({ detail: '실행을 찾을 수 없어요.' });
  vi.stubGlobal('fetch', async () =>
    down ? new Response(refusal, { status: 404 }) : new Response(JSON.stringify(server.run)));
  const feed = new RunFeed(7);
  feed.subscribe(() => {});
  await vi.advanceTimersByTimeAsync(0);
  expect(feed.get()).toMatchObject({ view: null, error: { status: 404, message: '실행을 찾을 수 없어요.' } });

  down = false;
  feed.reload();
  await vi.advanceTimersByTimeAsync(0);
  expect(feed.get()).toMatchObject({ error: null, view: { run: { clock: server.run.clock } } });

  down = true;
  live.reconnect.forEach((f) => f());
  await vi.advanceTimersByTimeAsync(0);
  expect(feed.get()).toMatchObject({ error: { status: 404 }, view: { run: { id: 7 } } });

  down = false;
  server.advance(5);
  live.handler!(server.patch()); // 조각이 오면 서버가 살아난 것이다
  await vi.advanceTimersByTimeAsync(0);
  expect(feed.get()).toMatchObject({ error: null, view: { run: { clock: server.run.clock } } });
});

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { isUnlinked } from '../api/client';
import { emptyResult, LiveTaken, type TeamLiveAnswer, type TeamLiveRow } from '../api/liveStrategy';
import type { TeamResult } from '../api/strategyResult';
import { LiveStrategies, POLL_MS, type LiveOwner, type Owners } from './liveStrategies';

const REQUEST = { source: 'buy(1주)', codes: ['042700'], leader: null, cash: 10_000_000, fee_pct: 0.015, tax_pct: 0.2 };
const at = (minute: number) => `2026-12-29T10:${String(minute).padStart(2, '0')}:00+09:00`;
const fill = (minute: number) => ({ code: '042700', bar_close_time: at(minute), side: 'buy' as const, shares: 1, price: 100, reason: 'strategy' as const, profit: null, ordered_at: at(minute - 1), conditions: [] });

/** 진짜 서버처럼 봉마다의 결과를 쌓아 두고, after 뒤의 것만 준다. 메모리에만 있어서 다시 켜면 모두 사라진다 */
class FakeServer {
  rows: (TeamLiveRow & { bars: Partial<TeamResult>[]; pending: TeamLiveAnswer['pending_orders'] })[] = [];
  calls: string[] = [];
  missing = false;
  down = false;
  private made = 0;

  add(source = REQUEST.source) {
    const row: FakeServer['rows'][number] = {
      ...REQUEST, source, id: `s${++this.made}`, kind: /buy\(/.test(source) ? 'trade' : 'chart', state: 'on', started_at: at(0), errors: [], bars: [], pending: [],
    };
    this.rows.push(row);
    return row;
  }
  restart() {
    this.rows = [];
  }

  private read(id: string, after: number) {
    const row = this.rows.find((r) => r.id === id);
    if (!row) return [404, { detail: '없는 전략입니다.' }] as const;
    const fresh = row.bars.slice(after);
    // 새 봉이 없어도 거래 횟수는 지금 값을 준다
    const result = (fresh.length ? fresh : [{ trade_count: row.bars.at(-1)?.trade_count ?? null }])
      .reduce<TeamResult>((all, bar) => ({ ...all, ...bar, fills: [...all.fills, ...(bar.fills ?? [])] }), emptyResult());
    return [200, { id, state: row.state, errors: row.errors, next: row.bars.length, pending_orders: row.pending, result }] as const;
  }

  readonly fetch = async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? 'GET';
    this.calls.push(`${method} ${url.replace('/market/strategy/live', '') || '/'}`);
    const reply = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
    if (this.down) throw new TypeError('연결 끊김');
    if (this.missing) return reply(404, { detail: 'Not Found' });
    const [, id, after] = /live\/(\w+)\?after=(\d+)/.exec(url) ?? [];
    if (id === undefined) {
      if (method === 'GET') return reply(200, { strategies: this.rows.map(({ bars: _, pending: __, ...row }) => row) });
      const { source } = JSON.parse(String(init.body)) as typeof REQUEST;
      if (source === '틀린 전략') return reply(200, { ok: false, id: null, errors: [{ line: 1, column: 1, type: 'E_PARSE', message: '틀렸어요' }] });
      const kind = /buy\(/.test(source) ? 'trade' : 'chart';
      if (this.rows.some((r) => r.kind === kind && r.state === 'on')) return reply(409, { detail: '이미 켜져 있습니다.' });
      this.rows = this.rows.filter((r) => r.kind !== kind);
      return reply(200, { ok: true, id: this.add(source).id, errors: [] });
    }
    const row = this.rows.find((r) => r.id === id);
    if (method === 'DELETE' && row) Object.assign(row, { state: 'off', pending: [] });
    const [status, body] = this.read(id, Number(after));
    return reply(status, body);
  };
}

function memory(saved: Record<string, LiveOwner> = {}): Owners & { saved: Record<string, LiveOwner> } {
  const box = { saved, read: () => box.saved, write: (next: Record<string, LiveOwner>) => void (box.saved = next) };
  return box;
}

let server: FakeServer;
const OWNER = { id: 7, name: '하이닉스 따라 사기' };
const entries = (live: LiveStrategies) => live.board.get().entries ?? [];
const polls = () => server.calls.filter((c) => c.startsWith('GET /s')).length;
const tick = (times = 1) => vi.advanceTimersByTimeAsync(POLL_MS * times);

beforeEach(() => {
  vi.useFakeTimers();
  server = new FakeServer();
  vi.stubGlobal('fetch', server.fetch);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('켜 둔 전략(#115)', () => {
  it('켜면 곧바로 결과를 묻고, 그 뒤로는 3초마다 새로 생긴 것만 받아 잇는다', async () => {
    const live = new LiveStrategies(memory());
    const off = live.watch();
    await tick(0);
    const made = await live.start(REQUEST, OWNER);
    expect([made.kind, made.state, made.owner, made.read]).toEqual(['trade', 'on', OWNER, true]);

    server.rows[0]!.bars.push({ fills: [fill(1)], trade_count: 1 });
    server.rows[0]!.pending = [{ code: '042700', side: 'buy', shares: 1 }];
    await tick();
    server.rows[0]!.bars.push({ fills: [fill(2)], trade_count: 2 });
    await tick();
    await tick();

    const [entry] = entries(live);
    expect(entry!.result.fills.map((f) => f.bar_close_time)).toEqual([at(1), at(2)]);
    expect([entry!.result.trade_count, entry!.next, entry!.pending]).toEqual([2, 2, [{ code: '042700', side: 'buy', shares: 1 }]]);
    expect(server.calls.filter((c) => c.startsWith('GET /s'))).toEqual(['GET /s1?after=0', 'GET /s1?after=0', 'GET /s1?after=1', 'GET /s1?after=2']);
    off();
  });

  it('끄면 남은 결과를 받고 꺼진 것으로 두며, 더 묻지 않는다', async () => {
    const live = new LiveStrategies(memory());
    const off = live.watch();
    const { id } = await live.start(REQUEST, OWNER);
    server.rows[0]!.bars.push({ fills: [fill(1)] });
    server.rows[0]!.pending = [{ code: '042700', side: 'sell', shares: 1 }];
    await live.stop(id);
    expect(server.calls.at(-1)).toBe('DELETE /s1?after=0');
    const [entry] = entries(live);
    expect([entry!.state, entry!.pending, entry!.result.fills.length]).toEqual(['off', [], 1]);

    const before = server.calls.length;
    await tick(5);
    expect(server.calls.length).toBe(before);
    off();
  });

  it('켜져 있는 것이 없으면 묻지 않는다', async () => {
    const live = new LiveStrategies(memory());
    const off = live.watch();
    await tick(5);
    expect(server.calls).toEqual(['GET /']);
    expect(entries(live)).toEqual([]);
    off();
  });

  it('새로 고치면 서버에 켜져 있는 것을 읽어 처음부터 다시 받고, 어느 전략을 켠 것인지 기억한다', async () => {
    const row = server.add();
    row.bars.push({ fills: [fill(1)] }, { fills: [fill(2)] });
    const other = server.add('plot(close)');
    const owners = memory({ [row.id]: OWNER, old: { id: 1, name: '지난 전략' } });
    const live = new LiveStrategies(owners);
    const off = live.watch();
    await tick(0);
    const [trade, chart] = entries(live);
    expect([trade!.id, trade!.owner, trade!.result.fills.length, trade!.next, trade!.request]).toEqual([row.id, OWNER, 2, 2, REQUEST]);
    expect([chart!.id, chart!.kind, chart!.owner]).toEqual([other.id, 'chart', null]);
    expect(owners.saved).toEqual({ [row.id]: OWNER });

    row.bars.push({ fills: [fill(3)] });
    await tick();
    expect(entries(live)[0]!.result.fills.length).toBe(3);
    off();
  });

  it('꺼진 것은 남은 결과를 한 번만 받는다', async () => {
    const row = server.add();
    row.bars.push({ fills: [fill(1)] });
    row.state = 'off';
    const live = new LiveStrategies(memory());
    const off = live.watch();
    await tick(4);
    expect(entries(live)[0]!.result.fills.length).toBe(1);
    expect(polls()).toBe(1);
    off();
  });

  it('서버가 다시 켜져 번호가 404 가 되면 사라진 것으로 두고 받아 둔 결과는 남긴다', async () => {
    const owners = memory();
    const live = new LiveStrategies(owners);
    const off = live.watch();
    const { id } = await live.start(REQUEST, OWNER);
    server.rows[0]!.bars.push({ fills: [fill(1)] });
    server.rows[0]!.pending = [{ code: '042700', side: 'buy', shares: 1 }];
    await tick();
    server.restart();
    await tick();
    const [entry] = entries(live);
    expect([entry!.id, entry!.gone, entry!.state, entry!.pending, entry!.result.fills.length]).toEqual([id, true, 'off', [], 1]);
    expect(owners.saved).toEqual({});

    const before = server.calls.length;
    await tick(3);
    expect(server.calls.length).toBe(before);

    // 다시 켜면 새 번호로 처음부터 받는다
    const again = await live.start(REQUEST, OWNER);
    expect(entries(live).map((e) => [e.id, e.gone, e.result.fills.length])).toEqual([[again.id, false, 0]]);
    off();
  });

  it('돌다가 멈추면 까닭을 두고 더 묻지 않는다', async () => {
    const live = new LiveStrategies(memory());
    const off = live.watch();
    await live.start(REQUEST, OWNER);
    Object.assign(server.rows[0]!, { state: 'error', errors: [{ line: null, column: null, type: 'E_RUN', message: '봉이 잘못됐어요' }] });
    await tick();
    const [entry] = entries(live);
    expect([entry!.state, entry!.errors[0]!.message]).toEqual(['error', '봉이 잘못됐어요']);
    const before = server.calls.length;
    await tick(3);
    expect(server.calls.length).toBe(before);
    off();
  });

  it('같은 종류가 이미 켜져 있으면(409) 까닭을 던지고, 켜져 있는 것을 읽어 보여 준다', async () => {
    const taken = server.add();
    const live = new LiveStrategies(memory());
    const failed = await live.start(REQUEST, OWNER).catch((e: unknown) => e);
    expect(failed).toBeInstanceOf(LiveTaken);
    await tick(0);
    expect(entries(live).map((e) => [e.id, e.owner])).toEqual([[taken.id, null]]);
  });

  it('매매 전략과 차트 전략은 하나씩 함께 켤 수 있다', async () => {
    const live = new LiveStrategies(memory());
    await live.start(REQUEST, OWNER);
    await live.start({ ...REQUEST, source: 'plot(close)' }, { id: 8, name: '선 긋기' });
    expect(entries(live).map((e) => [e.kind, e.owner?.id])).toEqual([['trade', 7], ['chart', 8]]);
  });

  it('코드가 틀리면 켜지 않고 까닭을 던진다', async () => {
    const live = new LiveStrategies(memory());
    const failed = await live.start({ ...REQUEST, source: '틀린 전략' }, OWNER).catch((e: unknown) => e);
    expect((failed as Error).message).toBe('1번째 줄: 틀렸어요');
    expect(entries(live)).toEqual([]);
  });

  it('서버에 켜 두는 기능이 없으면 "아직 연결되지 않았어요"로 두고 묻지 않는다', async () => {
    server.missing = true;
    const live = new LiveStrategies(memory());
    const off = live.watch();
    await tick(3);
    expect(isUnlinked(live.board.get().error)).toBe(true);
    expect(live.board.get().entries).toBeNull();
    expect(server.calls).toEqual(['GET /']);
    off();
  });

  it('묻다가 연결이 끊기면 까닭을 두고, 이어지면 놓친 것부터 다시 받는다', async () => {
    const live = new LiveStrategies(memory());
    const off = live.watch();
    await live.start(REQUEST, OWNER);
    server.down = true;
    server.rows[0]!.bars.push({ fills: [fill(1)] });
    await tick();
    expect(entries(live)[0]!.error?.message).toContain('연결하지 못했어요');
    server.down = false;
    await tick();
    const [entry] = entries(live);
    expect([entry!.error, entry!.result.fills.length]).toEqual([null, 1]);
    off();
  });

  it('보는 화면이 없으면 켜져 있어도 묻지 않는다', async () => {
    const live = new LiveStrategies(memory());
    const off = live.watch();
    await live.start(REQUEST, OWNER);
    off();
    const before = server.calls.length;
    await tick(3);
    expect(server.calls.length).toBe(before);
  });
});

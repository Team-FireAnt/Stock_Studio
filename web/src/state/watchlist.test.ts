import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { StockRef } from '../api/types';
import type { Shared } from './shared';

const server = vi.hoisted(() => ({ rows: new Set<string>(), down: false, delays: [] as number[] }));
vi.mock('../api/live', () => ({ onReconnect: () => () => {} }));
vi.mock('../api/client', () => {
  class ApiError extends Error {}
  /** 요청은 닿은 때에 처리되고, 답은 정한 시간(ms) 뒤에 온다 */
  const answer = async <T,>(job: () => T): Promise<T> => {
    const failed = server.down;
    const value = failed ? undefined : job();
    await new Promise((ok) => setTimeout(ok, server.delays.shift() ?? 10));
    if (failed) throw new ApiError('저장하지 못했어요.');
    return value as T;
  };
  const symbol = (path: string) => path.split('/').at(-1)!;
  return {
    ApiError,
    api: {
      get: () => answer(() => [...server.rows].map((s) => ({ symbol: s, name: s, market: 'KOSPI', price: 1 }))),
      put: (path: string) => answer(() => void server.rows.add(symbol(path))),
      del: (path: string) => answer(() => void server.rows.delete(symbol(path))),
    },
  };
});

/** 훅 없이 목록과 알림을 들여다본다 */
const held = vi.hoisted(() => ({ list: null as unknown as Shared<StockRef[]>, toast: vi.fn(), toastError: vi.fn() }));
vi.mock('./toast', () => held);
vi.mock('./shared', async (load) => {
  const { shared } = await load<typeof import('./shared')>();
  return { shared: (...args: Parameters<typeof shared>) => (held.list = shared(...args) as typeof held.list) };
});

const stock = { symbol: 'A', name: 'A', market: 'KOSPI' as const };

beforeEach(() => {
  vi.resetModules();
  vi.useFakeTimers();
  vi.clearAllMocks();
  Object.assign(server, { down: false, delays: [] });
});
afterEach(() => vi.useRealTimers());

async function open(...rows: string[]) {
  server.rows = new Set(rows);
  const { toggleWatch } = await import('./watchlist');
  held.list.subscribe(() => {});
  await vi.advanceTimersByTimeAsync(1_000);
  const click = async (wait = 100) => {
    toggleWatch(stock);
    await vi.advanceTimersByTimeAsync(wait);
  };
  return { click, starred: () => held.list.get()!.map((q) => q.symbol) };
}
const undo = async () => {
  held.toast.mock.lastCall![0].action.onClick();
  await vi.advanceTimersByTimeAsync(100);
};

it.each([0, 5, 12, 18, 25, 40])('%dms 사이를 두고 두 번 누르면 별과 서버가 마지막에 누른 대로 끝난다', async (gap) => {
  const { click, starred } = await open();
  server.delays = [15, 30, 5, 5];
  await click(gap);
  await click(1_000);
  expect([starred(), [...server.rows]]).toEqual([[], []]);
});

it('뺀 종목은 되돌리기로 다시 넣는다', async () => {
  const { click, starred } = await open('A');
  await click();
  await undo();
  expect([starred(), [...server.rows]]).toEqual([['A'], ['A']]);
});

it('그사이 다시 넣었으면 되돌리기는 아무것도 빼지 않는다', async () => {
  const { click, starred } = await open('A');
  await click();
  await click();
  await undo();
  expect([starred(), [...server.rows]]).toEqual([['A'], ['A']]);
});

it('서버가 받지 않으면 별을 되돌리고 까닭을 알린다', async () => {
  const { click, starred } = await open('A');
  server.down = true;
  await click(0);
  expect(starred()).toEqual([]);
  await vi.advanceTimersByTimeAsync(100);
  expect(starred()).toEqual(['A']);
  expect(held.toastError).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ message: '저장하지 못했어요.' }));
});

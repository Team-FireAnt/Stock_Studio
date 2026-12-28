import { beforeAll, beforeEach, expect, it, vi } from 'vitest';
import type { RunRow, Strategy } from '../api/types';

const wire = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), say: (_: unknown[]) => {} }));
vi.mock('../api/client', async (load) => ({ ...(await load<object>()), api: { get: wire.get, post: wire.post } }));
vi.mock('../api/live', () => ({ onReconnect: () => () => {}, listen: (_: string, f: typeof wire.say) => ((wire.say = f), () => {}) }));
import { create, nameOf, readOn, runOf, strategies, switched } from './strategies';

const run = (strategy_id: number, more: Partial<RunRow> = {}) =>
  ({ id: strategy_id * 10, strategy_id, status: 'running', pnl: 0, ...more }) as RunRow;
const row = (id: number, on: RunRow | null = null) => ({ id, run: on }) as Strategy;
const map = (...runs: RunRow[]) => new Map(runs.map((r) => [r.strategy_id, r]));
const settle = () => new Promise((ok) => setTimeout(ok));

beforeAll(() => {
  vi.stubGlobal('document', new EventTarget());
  wire.get.mockResolvedValue([]);
  strategies.subscribe(() => {});
});
beforeEach(() => void wire.get.mockReset());

it('목록에서 켜 둔 것을 읽되, 이미 아는 것은 채널로 받은 새 손익을 지킨다', () => {
  const known = map(run(1, { pnl: 500 }), run(2), run(3));
  const answer = [row(1, run(1)), row(2, run(2, { status: 'paused' })), row(3), row(4, run(4)), row(5)];
  const read = readOn(answer, known);
  expect([...read.keys()]).toEqual([1, 2, 4]);
  expect([read.get(1)?.pnl, read.get(2)?.status]).toEqual([500, 'paused']);
});

it('손익만 바뀐 것은 켜고 끈 것이 아니다', () => {
  const before = map(run(1), run(2));
  expect(switched(before, map(run(1, { pnl: 9 }), run(2)))).toBe(false);
  expect(switched(before, map(run(1)))).toBe(true);
  expect(switched(before, map(run(1), run(2, { status: 'halted' })))).toBe(true);
  expect(switched(before, map(run(1), run(2, { id: 21 })))).toBe(true); // 고친 코드로 다시 켰다
  expect(switched(before, map(run(1), run(3)))).toBe(true);
});

it('다른 곳에서 켜거나 끄면 바로 알고 목록도 다시 읽는다. 손익이 바뀔 때마다 읽지는 않는다', async () => {
  wire.get.mockResolvedValue([row(1, run(1))]);
  wire.say([run(1)]);
  expect(runOf(1)?.id).toBe(10);
  await settle();
  wire.say([run(1, { pnl: 700 })]);
  await settle();
  expect([runOf(1)?.pnl, wire.get.mock.calls.length]).toEqual([700, 1]);

  // 끄기 전에 보낸 목록의 답이 끈 뒤에 와도 다시 켜진 것처럼 보이지 않는다
  let late = (_: unknown) => {};
  wire.get.mockReturnValueOnce(new Promise((ok) => (late = ok))).mockResolvedValueOnce([row(1)]);
  void strategies.reload();
  wire.say([]);
  late([row(1, run(1))]);
  await settle();
  expect([runOf(1), strategies.get()?.[0]?.run]).toEqual([undefined, null]);
});

it('켜 둔 전략은 지금 이름으로 부르고, 지운 전략이면 켤 때의 이름으로 부른다', () => {
  wire.get.mockReturnValue(new Promise(() => {}));
  strategies.set([{ ...row(1), name: '바꾼 이름' }]);
  expect([nameOf(run(1, { name: '옛 이름' })), nameOf(run(2, { name: '지운 전략' }))]).toEqual(['바꾼 이름', '지운 전략']);
});

it('새 전략은 바로 목록의 맨 위에 보인다', async () => {
  wire.get.mockReturnValue(new Promise(() => {}));
  wire.post.mockResolvedValue(row(7));
  await create('가'.repeat(70));
  expect(strategies.get()?.map((s) => s.id)).toEqual([7, 1]);
  expect(wire.post.mock.lastCall).toEqual(['/strategies', { name: '가'.repeat(60), source: undefined }]);
});

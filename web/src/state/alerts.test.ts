import { expect, it, vi } from 'vitest';

const wire = vi.hoisted(() => ({ say: (_: object) => {}, answer: (_: object[]) => {}, list: null as unknown as { get: () => { id: number }[] } }));
vi.mock('../api/live', () => ({ onReconnect: () => () => {}, listen: (_: string, f: typeof wire.say) => ((wire.say = f), () => {}) }));
vi.mock('../api/client', () => ({ ApiError: Error, api: { get: () => new Promise((ok) => (wire.answer = ok)) } }));
vi.mock('./shared', async (load) => {
  const { shared } = await load<typeof import('./shared')>();
  return { shared: (...args: Parameters<typeof shared>) => (wire.list = shared(...args) as unknown as typeof wire.list) };
});
import './alerts';

it('목록을 읽는 사이에 온 알림을 잃지도, 두 번 보여 주지도 않는다', async () => {
  (wire.list as unknown as { subscribe: (f: () => void) => void }).subscribe(() => {});
  const ids = () => wire.list.get().map((a) => a.id);
  wire.say({ id: 12 }); // 서버가 답을 만든 뒤에 생겼다
  wire.answer([{ id: 11 }, { id: 10 }]);
  await vi.waitFor(() => expect(ids()).toEqual([12, 11, 10]));
  wire.say({ id: 11 }); // 답에 이미 들어 있던 알림이 늦게 왔다
  wire.say({ id: 13 });
  expect(ids()).toEqual([13, 12, 11, 10]);
});

it('서버가 다시 켜져 번호가 처음부터 다시 시작하면 옛 알림을 남기지 않는다', async () => {
  const ids = () => wire.list.get().map((a) => a.id);
  expect(ids()).toEqual([13, 12, 11, 10]); // 앞의 시험에서 받아 둔 것
  const read = (wire.list as unknown as { reload: () => Promise<void> }).reload();
  wire.say({ id: 2, t: 200 }); // 읽는 사이에 왔다
  wire.answer([{ id: 1, t: 100 }]);
  await read;
  expect(ids()).toEqual([2, 1]);

  const again = (wire.list as unknown as { reload: () => Promise<void> }).reload();
  wire.answer([]);
  await again;
  expect(ids()).toEqual([]);
});

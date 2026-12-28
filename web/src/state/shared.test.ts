import { afterEach, beforeEach, expect, it, vi } from 'vitest';

const { get, onReconnect } = vi.hoisted(() => ({ get: vi.fn(), onReconnect: vi.fn() }));
vi.mock('../api/client', async (load) => ({ ...(await load<object>()), api: { get } }));
vi.mock('../api/live', () => ({ onReconnect }));
import { shared } from './shared';

const quiet = () => {};
const settle = () => vi.advanceTimersByTimeAsync(0);
let reconnect = quiet;

beforeEach(() => {
  vi.useFakeTimers();
  get.mockReset();
  onReconnect.mockImplementation((f: () => void) => {
    reconnect = f;
    return quiet;
  });
});
afterEach(() => vi.useRealTimers());

it('몇 군데에서 읽어도 요청과 구독은 하나이고, 아무도 읽지 않으면 1초 뒤에 끊는다', async () => {
  get.mockResolvedValue(1);
  const unfollow = vi.fn();
  const follow = vi.fn(() => unfollow);
  const value = shared<number>('/x', follow);
  const offs = [value.subscribe(quiet), value.subscribe(quiet)];
  await settle();
  expect([get.mock.calls.length, follow.mock.calls.length, value.get()]).toEqual([1, 1, 1]);

  offs[0]!();
  vi.advanceTimersByTime(2_000);
  expect(unfollow).not.toHaveBeenCalled();
  offs[1]!();
  vi.advanceTimersByTime(500);
  const again = value.subscribe(quiet); // 화면을 옮기며 바로 다시 읽었다
  vi.advanceTimersByTime(2_000);
  expect([unfollow.mock.calls.length, follow.mock.calls.length]).toEqual([0, 1]);
  again();
  vi.advanceTimersByTime(1_000);
  expect(unfollow).toHaveBeenCalledOnce();
});

it('먼저 보낸 요청이 나중에 도착하면 버린다', async () => {
  const answers: ((v: string) => void)[] = [];
  get.mockImplementation(() => new Promise((ok) => answers.push(ok)));
  const value = shared<string>('/x');
  value.subscribe(quiet);
  void value.reload();
  answers[1]!('새 값');
  answers[0]!('옛 값');
  await settle();
  expect(value.get()).toBe('새 값');
});

it('REST 로 읽은 값은 화면에 그리기 전에 먼저 알려 준다', async () => {
  get.mockResolvedValue(7);
  const order: string[] = [];
  const value = shared<number>('/x', undefined, (data, held) => {
    order.push(`먼저 ${data} (있던 값 ${held})`);
    return data;
  });
  value.subscribe(() => order.push(`화면 ${value.get()}`));
  await settle();
  expect(order).toEqual(['먼저 7 (있던 값 undefined)', '화면 7']);
});

it('다시 읽다가 실패해도 있던 값은 남고, 다시 이어지면 새로 읽는다', async () => {
  get.mockResolvedValueOnce('처음').mockRejectedValueOnce(new Error('끊김')).mockResolvedValueOnce('나중');
  const value = shared<string>('/x');
  value.subscribe(quiet);
  await settle();
  await value.reload();
  expect(value.get()).toBe('처음');
  reconnect();
  await settle();
  expect(value.get()).toBe('나중');
});

it('실패한 채로 닫았다가 바로 다시 열면 한 번 더 읽는다', async () => {
  get.mockRejectedValueOnce(new Error('끊김')).mockResolvedValueOnce('값');
  const value = shared<string>('/x');
  const off = value.subscribe(quiet);
  await settle();
  off();
  value.subscribe(quiet);
  await settle();
  expect(value.get()).toBe('값');
});

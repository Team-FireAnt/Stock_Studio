import { beforeEach, expect, it, vi } from 'vitest';
import type { RunRow, Strategy } from '../api/types';

const { readAccount, post, pickStock, toast, toastError, on, reload } = vi.hoisted(() => ({
  readAccount: vi.fn(), post: vi.fn(), pickStock: vi.fn(), toast: vi.fn(), toastError: vi.fn(), on: new Map<number, unknown>(), reload: vi.fn(),
}));
vi.mock('../api/client', () => ({ api: { post } }));
vi.mock('./account', () => ({ readAccount }));
vi.mock('./search', () => ({ pickStock }));
vi.mock('./toast', () => ({ toast, toastError }));
vi.mock('./strategies', () => ({
  runOf: (id: number) => on.get(id), nameOf: () => rows[0]!.name, strategies: { get: () => rows, reload },
}));
vi.mock('./store', async (load) => {
  const real = await load<typeof import('./store')>();
  return { ...real, createStore: (initial: unknown) => (stores.push(real.createStore(initial)), stores.at(-1)) };
});
const stores: { get: () => unknown }[] = vi.hoisted(() => []);
let rows: Strategy[] = vi.hoisted(() => []);
import { closeOffQuestion, livePath, pressLamp, saveBeforeStart, switchOn, switchOnAgain } from './switching';

const [busy, question] = stores as [{ get: () => Map<number, string> }, { get: () => unknown }];
const source = 'strategy "따라 사기"\n\non bar_close(1m) {\n    stop_loss(target, 3%)\n}\n';
const strategy = { id: 3, name: '따라 사기', source, ok: true, needs_stock: false, chart_only: false } as Strategy;
const run = { id: 30, strategy_id: 3, name: '따라 사기', status: 'running', status_note: '' } as RunRow;
const go = vi.fn();
const held = { symbol: '042700', run_id: 30 };

beforeEach(() => {
  vi.resetAllMocks();
  on.clear();
  rows = [strategy];
  saveBeforeStart(async () => null);
  closeOffQuestion();
  post.mockResolvedValue(run);
  readAccount.mockResolvedValue({ positions: [{ symbol: '005930', run_id: null }] });
});

it('꺼진 등을 누르면 저장한 뒤에 켜고, 실행 상황으로 가는 길을 알려 준다', async () => {
  const order: string[] = [];
  saveBeforeStart(async (id) => (order.push(`저장 ${id}`), null));
  post.mockImplementation(async () => (order.push(`켜기, 그동안 ${busy.get().get(3)}`), { ...run, status_note: '장이 열리면 판단해요.' }));
  reload.mockImplementation(async () => void order.push('목록'));
  await pressLamp(strategy, go);
  expect(order).toEqual(['저장 3', '켜기, 그동안 켜는 중', '목록']);
  expect(post.mock.lastCall).toEqual(['/runs', { strategy_id: 3, mode: 'paper', symbol: undefined, restart: false }]);
  expect(busy.get().size).toBe(0);
  const said = toast.mock.lastCall![0];
  expect([said.title, said.text]).toEqual(['따라 사기', '켰어요. 장이 열리면 판단해요.']);
  said.action.onClick();
  expect(go).toHaveBeenCalledWith('/strategies/3/live');
});

it('저장하지 못하면 켜지 않고 까닭을 말한다', async () => {
  saveBeforeStart(async () => '서버에 연결하지 못했어요.');
  expect(await switchOn(strategy)).toBeNull();
  expect(post).not.toHaveBeenCalled();
  expect(toastError.mock.lastCall![0].message).toBe('고친 코드를 저장하지 못해서 켜지 않았어요. 서버에 연결하지 못했어요.');
});

it('비었거나 오류가 있던 전략도 저장해 보고 켠다. 여전히 켤 수 없으면 까닭을 말한다', async () => {
  const blank = { ...strategy, source: 'strategy "새 전략"\n\non bar_close(1m) {\n\n}\n', needs_stock: true };
  rows = [blank];
  await pressLamp(blank, go);
  expect([post.mock.calls.length, pickStock.mock.calls.length, toastError.mock.lastCall![0].message]).toEqual([
    0, 0, '아직 비어 있는 전략이에요. 조건을 적으면 켤 수 있어요.',
  ]);

  rows = [{ ...strategy, ok: false }];
  post.mockRejectedValueOnce(new Error('코드 6번째 줄에 오류가 있어요.'));
  await pressLamp(rows[0]!, go);
  expect([toastError.mock.lastCall![0].message, toast.mock.calls.length, busy.get().size]).toEqual(['코드 6번째 줄에 오류가 있어요.', 0, 0]);

  saveBeforeStart(async () => ((rows = [strategy]), null)); // 고친 것을 저장하면 목록의 줄도 새것이 된다
  await pressLamp(blank, go);
  expect(toast.mock.lastCall![0].text).toBe('켰어요. 조건이 맞으면 모의 계좌로 사고팔아요.');
});

it('종목이 없는 전략은 종목을 고르게 하고, 고르지 않으면 켜지 않는다', async () => {
  rows = [{ ...strategy, needs_stock: true }]; // 저장하면서 종목이 사라졌다
  pickStock.mockResolvedValueOnce(null).mockResolvedValueOnce({ symbol: '000660' });
  await pressLamp(strategy, go);
  expect([post.mock.calls.length, toast.mock.calls.length]).toEqual([0, 0]);
  await pressLamp(strategy, go);
  expect(post.mock.lastCall![1].symbol).toBe('000660');
  await switchOnAgain(strategy); // 다시 켤 때는 서버가 쓰던 종목을 그대로 쓴다
  expect([pickStock.mock.calls.length, post.mock.lastCall![1].restart]).toEqual([2, true]);
});

it('켜는 동안 또 눌러도 한 번만 켠다', async () => {
  let done = (_: unknown) => {};
  post.mockReturnValue(new Promise((ok) => (done = ok)));
  const first = switchOn(strategy);
  await Promise.resolve();
  expect(await switchOn(strategy)).toBeNull();
  done(run);
  expect(await first).toBe(run);
  expect(post).toHaveBeenCalledOnce();
});

it('켜진 등을 누르면 산 종목이 없을 때만 바로 끈다', async () => {
  on.set(3, run);
  rows = [{ ...strategy, name: '켠 뒤에 바꾼 이름' }];
  post.mockResolvedValue({ ...run, status_note: '전략을 껐어요.' });
  await pressLamp(strategy, go);
  expect(post.mock.lastCall).toEqual(['/runs/30/control', { action: 'stop' }]);
  expect(toast.mock.lastCall![0]).toEqual({ title: '켠 뒤에 바꾼 이름', text: '전략을 껐어요.' });

  post.mockClear();
  readAccount.mockResolvedValue({ positions: [{ symbol: '005930', run_id: 29 }, held] });
  await pressLamp(strategy, go);
  expect([post.mock.calls.length, question.get()]).toEqual([0, run]);
});

it('산 종목이 있는지 알아보는 동안에도 끄는 중이라고 하고, 그동안 또 눌러도 한 번만 끈다', async () => {
  on.set(3, run);
  let answer = (_: unknown) => {};
  readAccount.mockReturnValueOnce(new Promise((ok) => (answer = ok)));
  const first = pressLamp(strategy, go);
  expect(busy.get().get(3)).toBe('끄는 중');
  await pressLamp(strategy, go);
  answer({ positions: [] });
  await first;
  expect([readAccount.mock.calls.length, post.mock.calls.length, busy.get().size]).toEqual([1, 1, 0]);
});

it('산 종목이 있는지 알아보는 사이에 꺼졌으면 묻지도 다시 끄지도 않는다', async () => {
  on.set(3, run);
  readAccount.mockImplementation(async () => (on.clear(), { positions: [held] }));
  await pressLamp(strategy, go);
  expect([post.mock.calls.length, question.get(), toastError.mock.calls.length]).toEqual([0, null, 0]);
});

it('멈춰 둔 전략은 산 종목이 없어도 다시 켤지 끌지 묻고, 계좌를 읽지 못하면 아무것도 하지 않는다', async () => {
  const paused = { ...run, status: 'paused' as const };
  on.set(3, paused);
  await pressLamp(strategy, go);
  expect([post.mock.calls.length, question.get()]).toEqual([0, paused]);
  closeOffQuestion();
  readAccount.mockRejectedValue(new Error('끊겼어요'));
  await pressLamp(strategy, go);
  expect([post.mock.calls.length, question.get(), toastError.mock.lastCall![0].message]).toEqual([0, null, '끊겼어요']);
});

it('창을 띄울 때만, 띄우기 직전에 누른 목록을 닫는다', async () => {
  const before = vi.fn(() => expect([question.get(), pickStock.mock.calls.length]).toEqual([null, 0]));
  await pressLamp(strategy, go, before);
  on.set(3, run);
  await pressLamp(strategy, go, before);
  expect(before).not.toHaveBeenCalled();
  readAccount.mockResolvedValue({ positions: [held] });
  await pressLamp(strategy, go, before);
  expect([before.mock.calls.length, question.get()]).toEqual([1, run]);
  on.clear();
  closeOffQuestion();
  rows = [{ ...strategy, needs_stock: true }];
  await pressLamp(strategy, go, before);
  expect([before.mock.calls.length, pickStock.mock.calls.length]).toEqual([2, 1]);
});

it('실행 상황의 주소', () => {
  expect([livePath(3), livePath(3, 30)]).toEqual(['/strategies/3/live', '/strategies/3/live/30']);
});

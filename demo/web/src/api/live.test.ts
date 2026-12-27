import { afterEach, beforeEach, expect, it, vi } from 'vitest';

/** 손으로 움직이는 연결. 브라우저처럼 close() 를 불러도 상대가 답할 때까지는 닫혔다고 알리지 않는다 */
class Line {
  static readonly OPEN = 1;
  static all: Line[] = [];
  readyState = 0;
  sent: string[] = [];
  closed = false;
  onopen = () => {};
  onclose = () => {};
  onmessage = (_: { data: string }) => {};
  constructor() {
    Line.all.push(this);
  }
  send = (text: string) => void this.sent.push(text);
  close = () => void (this.closed = true);
  open() {
    this.readyState = Line.OPEN;
    this.onopen();
  }
  say(ch: string, d: unknown) {
    this.onmessage({ data: JSON.stringify([{ ch, d }]) });
  }
}
const newest = () => Line.all.at(-1)!;

let page: EventTarget;

beforeEach(() => {
  vi.resetModules(); // 연결은 모듈에 하나라서 시험마다 새로 읽는다
  vi.useFakeTimers({ now: 1_798_072_200_000 });
  Line.all = [];
  vi.stubGlobal('WebSocket', Line);
  vi.stubGlobal('location', { protocol: 'http:', host: 'x' });
  vi.stubGlobal('window', (page = new EventTarget()));
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

async function start() {
  const live = await import('./live');
  const heard: unknown[] = [];
  const again = vi.fn();
  live.listen('status', (d) => heard.push(d));
  live.onReconnect(again);
  return { live, heard, again };
}

it('말이 이어지는 동안에는 연결을 그대로 둔다', async () => {
  await start();
  newest().open();
  for (let i = 0; i < 10; i++) {
    vi.advanceTimersByTime(5_000);
    newest().say('status', i);
  }
  expect(Line.all).toHaveLength(1);
});

it('이어지자마자 서버가 멈춰도 알아채고 새로 잇는다. 이어지면 놓친 것을 다시 읽게 한다', async () => {
  const { live, heard, again } = await start();
  const old = newest();
  old.open();
  const stopped = Date.now();
  vi.advanceTimersByTime(17_000);
  expect(Line.all).toHaveLength(2);
  expect(old.closed).toBe(true);
  expect(live.lastHeard()).toBe(stopped);

  vi.advanceTimersByTime(17_000); // 새 연결에도 답이 없으면 또 새로 잇는다
  expect(Line.all).toHaveLength(3);
  expect(live.lastHeard()).toBe(stopped);

  newest().open();
  expect(newest().sent).toEqual(['{"op":"sub","ch":["status"]}']);
  expect(again).toHaveBeenCalledOnce();
  old.say('status', '밀려 있던 옛 값');
  newest().say('status', '새 값');
  old.onclose();
  vi.advanceTimersByTime(3_000);
  expect(heard).toEqual(['새 값']);
  expect(Line.all).toHaveLength(3);
});

it('떠날 때 연결을 닫고, 뒤로 가기로 되살아나면 바로 이어서 놓친 것을 다시 읽게 한다', async () => {
  const { again } = await start();
  const shown = (persisted: boolean) => page.dispatchEvent(Object.assign(new Event('pageshow'), { persisted }));
  const first = newest();
  first.open();
  shown(false); // 처음 열릴 때도 오는 소식이다
  expect(Line.all).toHaveLength(1);

  page.dispatchEvent(new Event('pagehide'));
  first.onclose();
  vi.advanceTimersByTime(60_000);
  expect(first.closed).toBe(true);
  expect(Line.all).toHaveLength(1); // 떠나 있는 동안에는 잇지 않는다
  shown(true);
  expect(Line.all).toHaveLength(2);
  newest().open();
  expect(again).toHaveBeenCalledOnce();
});

it('듣는 곳 하나가 실패해도 나머지는 값을 받는다', async () => {
  const { live, heard } = await start();
  const report = vi.fn();
  vi.stubGlobal('reportError', report);
  live.listen('alerts', () => {
    throw new Error('그리다 실패');
  });
  newest().open();
  newest().onmessage({ data: JSON.stringify([{ ch: 'alerts', d: 1 }, { ch: 'status', d: 2 }]) });
  expect(heard).toEqual([2]);
  expect(report).toHaveBeenCalledOnce();
});

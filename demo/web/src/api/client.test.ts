import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('./live', () => ({ onReconnect: () => () => {} }));
import { api, Reading } from './client';

describe('거듭 읽기', () => {
  /** 답이 wait(ms) 뒤에 오는 서버. 몇 번째 요청인지를 값으로 준다 */
  let wait = 0;
  let asked = 0;
  beforeEach(() => {
    vi.useFakeTimers();
    asked = 0;
    vi.stubGlobal('fetch', (_: string, { signal }: RequestInit) => {
      const n = ++asked;
      return new Promise((ok, no) => {
        setTimeout(() => ok(new Response(JSON.stringify(n))), wait);
        signal!.addEventListener('abort', () => no(signal!.reason));
      });
    });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  function read() {
    const heard: number[] = [];
    const failed = vi.fn();
    const reading = new Reading<number>('/orders', { done: (v) => heard.push(v), failed });
    return { reading, heard, failed };
  }

  it('답이 주기보다 늦어도 버리지 않고 기다려서 받는다', async () => {
    wait = 1_200;
    const { reading, heard } = read();
    reading.now();
    const timer = setInterval(reading.turn, 1_000);
    await vi.advanceTimersByTimeAsync(9_000);
    clearInterval(timer);
    expect(heard).toEqual([1, 2, 3, 4]); // 0, 2, 4, 6초에 묻고 1.2초 뒤에 받는다
  });

  it('새로 읽으라고 하면 가 있던 요청의 답은 버린다. 그만두면 아무 말도 하지 않는다', async () => {
    wait = 500;
    const { reading, heard, failed } = read();
    reading.now();
    await vi.advanceTimersByTimeAsync(100);
    reading.now();
    await vi.advanceTimersByTimeAsync(1_000);
    expect(heard).toEqual([2]);
    reading.now();
    reading.stop();
    await vi.advanceTimersByTimeAsync(1_000);
    expect(heard).toEqual([2]);
    expect(failed).not.toHaveBeenCalled();
  });
});

describe('실패한 까닭', () => {
  const answer = (status: number, body: string) => vi.stubGlobal('fetch', async () => new Response(body, { status }));
  const why = () => api.get('/x').then(() => '성공', (e: Error) => e.message);
  afterEach(() => vi.unstubAllGlobals());

  it.each([502, 503, 504])('서버 앞의 프록시가 준 %d 는 연결하지 못한 것으로 알린다', async (status) => {
    answer(status, '');
    expect(await why()).toBe('서버에 연결하지 못했어요. 서버가 켜져 있는지 확인해 주세요.');
  });
  it('서버가 문장을 주었으면 그 문장을 쓴다', async () => {
    answer(503, JSON.stringify({ detail: 'DB에 연결하지 못했어요.' }));
    expect(await why()).toBe('DB에 연결하지 못했어요.');
  });
  it('다른 오류는 번호를 함께 알린다', async () => {
    answer(500, '<html>');
    expect(await why()).toBe('요청을 처리하지 못했어요 (500).');
  });
});

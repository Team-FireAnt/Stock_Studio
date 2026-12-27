import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../api/client';
import type { Strategy } from '../../api/types';
import { StrategyFile, type Draft, type Drafts, type Remote } from './file';

/** 전략 하나만 있는 서버. 응답은 10ms 뒤에 온다 */
class Server implements Remote {
  writes: string[] = [];
  down = false;
  constructor(public source: string) {}
  private async answer<T>(f: () => T): Promise<T> {
    await new Promise((r) => setTimeout(r, 10));
    if (this.down) throw new ApiError('서버에 연결하지 못했어요.', 0);
    return f();
  }
  read = () => this.answer(() => ({ source: this.source }) as Strategy);
  // 진짜 서버처럼, 고치기 시작한 코드가 지금 저장된 것과 다르면 쓰지 않는다
  write = (_id: number, source: string, base: string) =>
    this.answer(() => {
      if (this.source !== base && this.source !== source) throw new ApiError('그사이 바뀌었어요.', 409);
      this.writes.push(source);
      this.source = source;
      return { source } as Strategy;
    });
}

class Shelf implements Drafts {
  readonly kept = new Map<string, Draft>();
  read = (key: string) => this.kept.get(key) ?? null;
  write = (key: string, draft: Draft | null) => void (draft ? this.kept.set(key, draft) : this.kept.delete(key));
}
const KEY = '1-500';

let server: Server;
let shelf: Shelf;
const open = (source = server.source, on: Drafts = shelf) =>
  new StrategyFile({ id: 1, created: 500, source }, server, on, () => {});

beforeEach(() => {
  vi.useFakeTimers();
  server = new Server('처음');
  shelf = new Shelf();
});
afterEach(() => vi.useRealTimers());

describe('저절로 저장하기', () => {
  it('마지막으로 고친 뒤 1초가 지나면 한 번 저장한다', async () => {
    const file = open();
    file.edit('처음 하', true);
    await vi.advanceTimersByTimeAsync(900);
    file.edit('처음 하나', true);
    await vi.advanceTimersByTimeAsync(900);
    expect(server.writes).toEqual([]);
    expect(shelf.kept.get(KEY)).toEqual({ base: '처음', source: '처음 하나' });
    await vi.advanceTimersByTimeAsync(200);
    expect(server.writes).toEqual(['처음 하나']);
    expect(file.dirty).toBe(false);
    expect(shelf.kept.size).toBe(0);
  });

  it('저장하는 동안 더 친 글자도 이어서 저장한다', async () => {
    const file = open();
    file.edit('1');
    const first = file.save();
    await vi.advanceTimersByTimeAsync(5);
    file.edit('12', true);
    await vi.advanceTimersByTimeAsync(100);
    expect(await first).toBe(true);
    expect(server.writes).toEqual(['1']);
    expect(shelf.kept.get(KEY)).toEqual({ base: '1', source: '12' });
    await vi.advanceTimersByTimeAsync(1_100);
    expect(server.writes).toEqual(['1', '12']);
    expect(file.dirty).toBe(false);
  });

  it('거듭 눌러도 같은 것을 두 번 저장하지 않는다', async () => {
    const file = open();
    file.edit('1');
    const all = Promise.all([file.save(), file.save(), file.save()]);
    await vi.advanceTimersByTimeAsync(100);
    expect(await all).toEqual([true, true, true]);
    expect(server.writes).toEqual(['1']);
  });
});

describe('서버가 꺼졌을 때', () => {
  it('실패를 알리고 초안을 남기며, 다시 켜진 뒤 저장한다', async () => {
    const file = open();
    server.down = true;
    file.edit('고침');
    await vi.advanceTimersByTimeAsync(1_100);
    expect(file.state.get().error?.message).toBe('서버에 연결하지 못했어요.');
    expect(shelf.kept.get(KEY)).toEqual({ base: '처음', source: '고침' });

    server.down = false;
    const done = file.save();
    await vi.advanceTimersByTimeAsync(50);
    expect(await done).toBe(true);
    expect(server.source).toBe('고침');
    expect(file.state.get().error).toBeNull();
  });

  it('화면을 다시 열면 초안부터 보여 주고 저장한다', async () => {
    shelf.kept.set(KEY, { base: '처음', source: '못 저장한 것' });
    const file = open();
    expect(file.source).toBe('못 저장한 것');
    await vi.advanceTimersByTimeAsync(1_100);
    expect(server.source).toBe('못 저장한 것');
    expect(shelf.kept.size).toBe(0);
  });

  it('지운 전략의 초안은 번호를 물려받은 새 전략에 나오지 않는다', () => {
    shelf.kept.set(KEY, { base: '처음', source: '지운 전략의 초안' });
    const fresh = new StrategyFile({ id: 1, created: 900, source: '새 전략' }, server, shelf, () => {});
    expect(fresh.state.get()).toMatchObject({ now: '새 전략', theirs: null });
  });

  it('이미 저장된 초안은 치운다', () => {
    shelf.kept.set(KEY, { base: '옛것', source: '처음' });
    expect(open().dirty).toBe(false);
    expect(shelf.kept.size).toBe(0);
  });
});

describe('두 곳에서 함께 고칠 때', () => {
  it('저장하기 전에 다른 곳에서 고쳤으면 덮어쓰지 않고 묻는다', async () => {
    const file = open();
    file.edit('여기');
    server.source = '저기';
    await vi.advanceTimersByTimeAsync(1_100);
    expect(server.writes).toEqual([]);
    expect(file.state.get()).toMatchObject({ now: '여기', theirs: '저기', saving: false });
    // 고르기 전에는 더 고쳐도 저장하지 않는다
    file.edit('여기 더', true);
    await vi.advanceTimersByTimeAsync(2_000);
    expect(server.writes).toEqual([]);
    expect(shelf.kept.get(KEY)?.source).toBe('여기 더');
  });

  it('여기 것을 고르면 저장하고, 저쪽 것을 고르면 바꾸되 되돌릴 수 있다', async () => {
    const mine = open();
    mine.edit('여기');
    mine.receive('저기');
    server.source = '저기';
    const done = mine.keepMine();
    await vi.advanceTimersByTimeAsync(50);
    expect(await done).toBe(true);
    expect(server.source).toBe('여기');

    const yours = open();
    yours.edit('또 여기');
    yours.receive('또 저기');
    yours.takeTheirs();
    expect(yours.state.get()).toMatchObject({ now: '또 저기', saved: '또 저기', theirs: null });
    yours.undo();
    expect(yours.source).toBe('또 여기');
  });

  it('저쪽에서 본래대로 되돌려 놓으면 멈췄던 저장을 잇는다', async () => {
    const file = open();
    file.edit('여기');
    file.receive('저기');
    await vi.advanceTimersByTimeAsync(2_000);
    expect(server.writes).toEqual([]);
    file.receive('처음');
    await vi.advanceTimersByTimeAsync(1_100);
    expect(server.writes).toEqual(['여기']);
  });

  it('고치지 않고 있었으면 새 코드를 바로 받아들인다', () => {
    const file = open();
    file.receive('다른 탭에서 고침');
    expect(file.state.get()).toMatchObject({ now: '다른 탭에서 고침', saved: '다른 탭에서 고침', theirs: null });
    expect(file.dirty).toBe(false);
  });

  it('저장하는 중에 읽은 목록에 흔들리지 않는다', async () => {
    const file = open();
    file.edit('1');
    const done = file.save();
    await vi.advanceTimersByTimeAsync(5); // 쓰는 중이다
    file.edit('12', true);
    file.receive('1');
    file.receive('처음');
    expect(file.state.get().theirs).toBeNull();
    await vi.advanceTimersByTimeAsync(2_000);
    expect(await done).toBe(true);
    expect(server.source).toBe('12');
  });

  it('같은 때에 저장해도 뒤에 온 쪽이 앞의 것을 덮지 않는다', async () => {
    const a = open('처음', new Shelf());
    const b = open('처음', new Shelf());
    a.edit('A');
    b.edit('B');
    const both = Promise.all([a.save(), b.save()]);
    await vi.advanceTimersByTimeAsync(200);
    expect(await both).toEqual([true, false]);
    expect(server.source).toBe('A');
    expect(b.state.get()).toMatchObject({ now: 'B', theirs: 'A' });
  });

  it('부딪쳤다는 답을 받고 읽어 보니 본래대로 돌아와 있으면 다시 저장한다', async () => {
    const file = open();
    file.edit('여기');
    server.source = '저기';
    void file.save();
    await vi.advanceTimersByTimeAsync(12); // 거절당했고, 저쪽 코드를 읽는 중이다
    server.source = '처음';
    await vi.advanceTimersByTimeAsync(1_100);
    expect(server.source).toBe('여기');
    expect(file.state.get()).toMatchObject({ theirs: null, error: null, saving: false });
  });

  it('부딪친 뒤 저쪽 코드를 읽지 못하면 까닭을 알리고, 다시 저장하면 그때 묻는다', async () => {
    const file = open();
    file.edit('여기');
    server.source = '저기';
    void file.save();
    await vi.advanceTimersByTimeAsync(12);
    server.down = true;
    await vi.advanceTimersByTimeAsync(50);
    expect(file.state.get()).toMatchObject({ theirs: null, saving: false, error: { status: 0 } });
    server.down = false;
    void file.save();
    await vi.advanceTimersByTimeAsync(50);
    expect(file.state.get()).toMatchObject({ now: '여기', theirs: '저기', error: null });
    expect(server.source).toBe('저기');
  });

  it('화면을 닫은 사이에 서버의 코드가 바뀌었으면 초안과 함께 묻는다', () => {
    shelf.kept.set(KEY, { base: '옛것', source: '초안' });
    expect(open().state.get()).toMatchObject({ now: '초안', saved: '옛것', theirs: '처음' });
  });
});

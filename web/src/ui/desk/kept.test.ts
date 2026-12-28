import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createKept } from './kept';
import { defineDesk } from './plans';
import { column, row, type Rule } from './tree';

const disk = new Map<string, string>();
let page: EventTarget & { visibilityState?: string };
const turn = (visibilityState: 'hidden' | 'visible') => {
  page.visibilityState = visibilityState;
  page.dispatchEvent(new Event('visibilitychange'));
};

beforeEach(() => {
  disk.clear();
  page = new EventTarget();
  vi.stubGlobal('document', page);
  vi.stubGlobal('localStorage', {
    getItem: (k: string) => disk.get(k) ?? null,
    setItem: (k: string, v: string) => void disk.set(k, v),
  });
});

const group = (tabs: string[], shown = tabs[0]) => ({ tabs, shown });

describe('기억하는 배치', () => {
  it('다른 탭을 보고 돌아오면 그사이 고친 배치를 따라간다', () => {
    const here = createKept('desk');
    const there = createKept('desk');
    here.set(group(['a', 'b']));
    turn('hidden');
    there.set(group(['a', 'c']));
    expect(here.get()).toEqual(group(['a', 'b'])); // 보고 있는 화면은 바뀌지 않는다
    turn('visible');
    expect(here.get()).toEqual(group(['a', 'c']));
    turn('hidden');
    there.set(null);
    turn('visible');
    expect(here.get()).toBeNull(); // 처음 배치로 돌린 것도 따라간다
  });

  it('앞에 있는 탭만 다르면 보던 것을 그대로 둔다', () => {
    const here = createKept('desk');
    here.set(group(['a', 'b'], 'a'));
    turn('hidden');
    createKept('desk').set(group(['a', 'b'], 'b'));
    turn('visible');
    expect(here.get()).toEqual(group(['a', 'b'], 'a'));
  });

  it('저장하지 못하는 브라우저에서도 돌아왔을 때 고친 배치가 남아 있다', () => {
    vi.spyOn(console, 'warn').mockImplementation(() => {});
    vi.stubGlobal('localStorage', {
      getItem: () => null,
      setItem: () => { throw new DOMException('가득 참', 'QuotaExceededError'); },
    });
    const here = createKept('desk');
    here.set(group(['a', 'b']));
    turn('hidden');
    turn('visible');
    expect(here.get()).toEqual(group(['a', 'b']));
  });

  it('너비가 다른 창의 배치를 지우지 않는다', () => {
    const rule: Rule = { label: '가', min: [100, 100], first: [100, 100] };
    const open = () => defineDesk('test', { a: rule, b: rule }, [
      { name: 'wide', from: 900, first: row('a', 'b') },
      { name: 'small', from: 0, first: column('a', 'b') },
    ]).plans;
    const [wide] = open();
    const [, small] = open();
    wide!.saved.set('넓은 창의 배치');
    small!.saved.set('좁은 창의 배치');
    expect(open().map((plan) => plan.saved.get())).toEqual(['넓은 창의 배치', '좁은 창의 배치']);
  });
});

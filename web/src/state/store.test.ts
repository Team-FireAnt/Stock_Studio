import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createSavedStore, createStore } from './store';

const disk = new Map<string, string>();
const tabs: ((e: { key: string | null }) => void)[] = [];
beforeEach(() => {
  disk.clear();
  tabs.length = 0;
  vi.stubGlobal('window', { addEventListener: (_: 'storage', f: (typeof tabs)[number]) => tabs.push(f) });
  vi.stubGlobal('localStorage', {
    getItem: (k: string) => disk.get(k) ?? null,
    setItem: (k: string, v: string) => void disk.set(k, v),
  });
});
const isNumber = (v: unknown): v is number => typeof v === 'number';

it('값이 정말 바뀔 때만 알린다', () => {
  const store = createStore({ n: 1 });
  const heard = vi.fn();
  const off = store.subscribe(heard);
  store.set((prev) => prev);
  expect(heard).not.toHaveBeenCalled();
  store.set({ n: 2 });
  expect(heard).toHaveBeenCalledOnce();
  off();
  store.set({ n: 3 });
  expect(heard).toHaveBeenCalledOnce();
});

it('저장한 값을 다시 읽고, 망가졌거나 모양이 다르면 처음 값을 쓴다', () => {
  createSavedStore('n', 0, isNumber).set(7);
  expect(createSavedStore('n', 0, isNumber).get()).toBe(7);
  disk.set('n', '{깨진');
  expect(createSavedStore('n', 0, isNumber).get()).toBe(0);
  disk.set('n', '"글자"');
  expect(createSavedStore('n', 0, isNumber).get()).toBe(0);
});

it('저장된 것이 없는 것과 null 을 저장한 것은 다르다', () => {
  const isTab = (v: unknown): v is string | null => v === null || typeof v === 'string';
  expect(createSavedStore('dock', 'watch', isTab).get()).toBe('watch');
  createSavedStore<string | null>('dock', 'watch', isTab).set(null);
  expect(createSavedStore('dock', 'watch', isTab).get()).toBeNull();
});

describe('탭 두 개', () => {
  const isList = (v: unknown): v is string[] => Array.isArray(v);
  const open = () => createSavedStore<string[]>('seen', [], isList);
  const add = (item: string) => (list: string[]) => [item, ...list];

  it('다른 탭이 저장한 것을 지우지 않고 거기에 더한다', () => {
    const [a, b] = [open(), open()];
    b.set(add('삼성전자'));
    a.set(add('하이닉스')); // 알림이 아직 오지 않았어도
    expect(a.get()).toEqual(['하이닉스', '삼성전자']);
    expect(JSON.parse(disk.get('seen')!)).toEqual(['하이닉스', '삼성전자']);
  });

  it('다른 탭에서 바꾸거나 모두 지우면 바로 따라간다', () => {
    const [a, b] = [open(), open()];
    const heard = vi.fn();
    a.subscribe(heard);
    b.set(add('삼성전자'));
    tabs[0]!({ key: '다른 것' });
    expect(a.get()).toEqual([]);
    tabs[0]!({ key: 'seen' });
    expect(a.get()).toEqual(['삼성전자']);
    disk.clear();
    tabs[0]!({ key: null });
    expect(a.get()).toEqual([]);
    expect(heard).toHaveBeenCalledTimes(2);
  });

  it('목록이 아닌 보기 설정은 다른 탭을 따라가지 않는다', () => {
    const [a, b] = [createSavedStore('n', 0, isNumber), createSavedStore('n', 0, isNumber)];
    a.set(1);
    b.set(2);
    expect(tabs).toHaveLength(0);
    a.set((n) => n + 10);
    expect([a.get(), b.get()]).toEqual([11, 2]);
  });

  it('저장하지 못해도 이번 화면에서는 바뀐다', () => {
    vi.spyOn(console, 'warn').mockImplementation(() => {});
    vi.stubGlobal('localStorage', { getItem: () => { throw new Error('막힘'); }, setItem: () => { throw new Error('막힘'); } });
    const a = open();
    a.set(add('하나'));
    a.set(add('둘'));
    expect(a.get()).toEqual(['둘', '하나']);
  });
});

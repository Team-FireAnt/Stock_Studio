import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Shape } from './shapes';

const line = (id: string, price = 100): Shape => ({ id, kind: 'hline', a: { t: 1, price } });
const KEY = 'stock-studio.shapes.A';
let saved: Map<string, string>;
let store: typeof import('./shapeStore').shapeStore;
let browser: EventTarget;

beforeEach(async () => {
  saved = new Map();
  vi.stubGlobal('localStorage', {
    getItem: (k: string) => saved.get(k) ?? null,
    setItem: (k: string, v: string) => void saved.set(k, v),
    removeItem: (k: string) => void saved.delete(k),
  });
  browser = new EventTarget();
  vi.stubGlobal('window', browser);
  vi.resetModules(); // 화면을 새로 연 것처럼 저장된 것부터 다시 읽는다
  store = (await import('./shapeStore')).shapeStore;
});

describe('그린 것의 저장', () => {
  it('종목마다 따로 저장하고, 새로 열어도 남아 있다', async () => {
    store.set('A', [line('1'), { id: '2', kind: 'text', a: { t: 5, price: 7 }, text: '메모' }]);
    store.set('B', [line('3')]);
    vi.resetModules();
    const again = (await import('./shapeStore')).shapeStore;
    expect(again.get('A').map((s) => s.id)).toEqual(['1', '2']);
    expect(again.get('B').map((s) => s.id)).toEqual(['3']);
    expect(again.canUndo('A')).toBe(false);
  });

  it('바꿀 때마다 한 단계씩 되돌린다', () => {
    store.set('A', [line('1')]);
    store.set('A', [line('1', 120)]);
    store.set('A', []);
    expect(saved.has(KEY)).toBe(false); // 다 지우면 저장한 것도 없앤다
    store.undo('A');
    expect(store.get('A')).toEqual([line('1', 120)]);
    store.undo('A');
    store.undo('A');
    store.undo('A'); // 더 되돌릴 것이 없으면 그대로다
    expect([store.get('A').length, store.canUndo('A')]).toEqual([0, false]);
  });

  it('같은 종목을 보는 차트에만 알린다', () => {
    const a = vi.fn();
    const b = vi.fn();
    const off = store.subscribe('A', a);
    store.subscribe('B', b);
    store.set('A', [line('1')]);
    store.undo('A');
    off();
    store.set('A', []);
    expect([a.mock.calls.length, b.mock.calls.length]).toEqual([2, 0]);
  });

  it('다른 탭에서 그리면 따라가고, 그 앞으로는 되돌리지 않는다', () => {
    const heard = vi.fn();
    store.subscribe('A', heard);
    store.set('A', [line('1')]);
    saved.set(KEY, JSON.stringify([line('1'), line('다른 탭')]));
    browser.dispatchEvent(Object.assign(new Event('storage'), { key: KEY }));
    expect(store.get('A').map((s) => s.id)).toEqual(['1', '다른 탭']);
    expect([heard.mock.calls.length, store.canUndo('A')]).toEqual([2, false]);
    browser.dispatchEvent(Object.assign(new Event('storage'), { key: 'stock-studio.theme' }));
    expect(heard).toHaveBeenCalledTimes(2);
  });

  it('저장된 것이 깨졌으면 성한 것만 읽고, 아예 못 읽으면 알리고 빈 차트로 시작한다', () => {
    const halfTrend = { id: '2', kind: 'trend', a: { t: 1, price: 2 } };
    saved.set(KEY, JSON.stringify([line('1'), halfTrend, { kind: 'hline' }, null, { ...line('3'), a: { t: 1, price: null } }]));
    expect(store.get('A').map((s) => s.id)).toEqual(['1']);
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
    saved.set('stock-studio.shapes.C', '{');
    expect(store.get('C')).toEqual([]);
    expect(warn).toHaveBeenCalledOnce();
    warn.mockRestore();
  });

  it('저장 공간이 막혀 있어도 이 화면에서는 보인다', () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
    vi.stubGlobal('localStorage', { getItem: () => null, setItem: () => { throw new Error('가득 참'); }, removeItem: () => {} });
    store.set('A', [line('1')]);
    expect(store.get('A')).toHaveLength(1);
    expect(warn).toHaveBeenCalledOnce();
    warn.mockRestore();
  });
});

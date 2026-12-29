import { describe, expect, it } from 'vitest';
import { SavedDrafts } from './drafts';

/** 탭들이 함께 쓰는 저장 공간 */
function browser() {
  const items = new Map<string, string>();
  const storage = {
    get length() {
      return items.size;
    },
    key: (i: number) => [...items.keys()][i] ?? null,
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => void items.set(key, value),
    removeItem: (key: string) => void items.delete(key),
  } as Storage;
  return { items, tab: (name: string) => new SavedDrafts(() => storage, name) };
}
const draft = (source: string) => ({ base: '처음', source });

describe('SavedDrafts', () => {
  it('다시 연 탭은 자기가 남긴 것을 찾는다', () => {
    const { tab } = browser();
    tab('a').write('1', draft('a가 고친 것'));
    tab('b').write('1', draft('b가 고친 것'));
    expect(tab('a').read('1')).toEqual(draft('a가 고친 것'));
    expect(tab('b').read('1')).toEqual(draft('b가 고친 것'));
  });

  it('저장을 마친 탭이 다른 탭의 것을 지우지 않는다', () => {
    const { tab } = browser();
    tab('a').write('1', draft('a가 고친 것'));
    tab('b').write('1', null);
    expect(tab('a').read('1')?.source).toBe('a가 고친 것');
  });

  it('처음 여는 탭은 닫힌 탭이 남긴 것을 넘겨받는다', () => {
    const { tab, items } = browser();
    tab('닫힌 탭').write('1', draft('남은 것'));
    const opened = tab('새 탭');
    expect(opened.has('1')).toBe(false);
    expect(opened.read('1')?.source).toBe('남은 것');
    expect(opened.has('1')).toBe(true);
    opened.write('1', null);
    expect(items.size).toBe(0);
  });

  it('번호가 비슷한 전략과 헷갈리지 않는다', () => {
    const { tab } = browser();
    tab('a').write('12', draft('열두 번째'));
    expect(tab('b').read('1')).toBeNull();
    tab('b').forget('1');
    expect(tab('a').has('12')).toBe(true);
  });

  it('지운 전략의 것은 어느 탭이 남겼든 치운다', () => {
    const { tab, items } = browser();
    tab('a').write('3', draft('a'));
    tab('b').write('3', draft('b'));
    tab('c').forget('3');
    expect(items.size).toBe(0);
  });

  it('남기지 못하면 알 수 있고, 알아볼 수 없는 값은 없는 것으로 본다', () => {
    const { tab, items } = browser();
    items.set('stock-studio.strategy-draft.1.a', '{"base": 3}');
    items.set('stock-studio.strategy-draft.2.a', '깨진 값');
    expect(tab('a').read('1')).toBeNull();
    expect(tab('a').read('2')).toBeNull();
    const full = new SavedDrafts(() => {
      throw new Error('막힘');
    }, 'a');
    full.write('1', draft('x'));
    expect(full.lost).toBe(true);
    expect(full.read('1')).toBeNull();
  });
});

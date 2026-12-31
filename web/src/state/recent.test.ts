import { expect, it, vi } from 'vitest';

const disk = vi.hoisted(() => {
  const saved = new Map<string, string>();
  vi.stubGlobal('localStorage', {
    getItem: (k: string) => saved.get(k) ?? null,
    setItem: (k: string, v: string) => void saved.set(k, v),
  });
  return saved;
});
import { addRecentSearch, addRecentStock, removeRecentStock } from './recent';

const saved = (key: string): unknown => JSON.parse(disk.get(key)!);

it('다시 본 종목은 맨 앞으로 옮기고, 열다섯 개를 넘으면 오래된 것을 버린다', () => {
  ['a', 'b', 'c', 'a'].forEach(addRecentStock);
  expect(saved('recent-stocks')).toEqual(['a', 'c', 'b']);
  removeRecentStock('c');
  expect(saved('recent-stocks')).toEqual(['a', 'b']);
  for (let i = 0; i < 20; i++) addRecentStock(`s${i}`);
  expect(saved('recent-stocks')).toHaveLength(15);
  expect(saved('recent-stocks')).toMatchObject({ 0: 's19', 14: 's5' });
});

it('검색 기록에는 가격 같은 그때의 값을 남기지 않는다', () => {
  const stock = { symbol: '005930', name: '삼성전자', market: 'KOSPI' as const };
  addRecentSearch({ ...stock, price: 1 } as typeof stock);
  expect(saved('recent-searches')).toEqual([stock]);
});

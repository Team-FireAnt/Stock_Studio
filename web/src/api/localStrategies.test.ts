import { beforeEach, describe, expect, it, vi } from 'vitest';
import { examplesFrom } from './alchemyExamples';
import type { Strategy, StrategyExample } from './types';
import { ApiError, api } from './client';

vi.mock('./live', () => ({ onReconnect: () => () => {} }));

beforeEach(() => {
  const kept = new Map<string, string>();
  vi.stubGlobal('localStorage', {
    getItem: (k: string) => kept.get(k) ?? null,
    setItem: (k: string, v: string) => void kept.set(k, v),
    removeItem: (k: string) => void kept.delete(k),
  });
});

const make = (name: string, source?: string) => api.post<Strategy>('/strategies', { name, source });
const list = () => api.get<Strategy[]>('/strategies');

describe('브라우저에 저장하는 전략', () => {
  it('만든 전략이 목록에 나오고, 새로 읽어도 남아 있다', async () => {
    const made = await make('첫 전략', 'code');
    expect(made).toMatchObject({ id: 1, name: '첫 전략', source: 'code', run: null, needs_stock: true });
    expect((await list()).map((s) => s.name)).toEqual(['첫 전략']);
    expect((await api.get<Strategy>('/strategies/1')).source).toBe('code');
  });

  it('코드를 주지 않으면 빈 코드로 만들고, 겹치는 이름에는 번호를 붙인다', async () => {
    expect((await make('새 전략')).source).toBe('');
    expect((await make('새 전략')).name).toBe('새 전략 2');
    expect((await make('새 전략')).name).toBe('새 전략 3');
  });

  it('코드와 이름을 고친다', async () => {
    await make('전략', 'a');
    expect((await api.put<Strategy>('/strategies/1', { source: 'b', base: 'a' })).source).toBe('b');
    expect((await api.put<Strategy>('/strategies/1', { name: '바꾼 이름' })).name).toBe('바꾼 이름');
    expect(await list()).toMatchObject([{ name: '바꾼 이름', source: 'b' }]);
  });

  it('다른 탭에서 먼저 고친 코드는 덮어쓰지 않고 409 로 알린다', async () => {
    await make('전략', 'a');
    await api.put('/strategies/1', { source: 'b', base: 'a' });
    const error = await api.put('/strategies/1', { source: 'c', base: 'a' }).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(409);
    expect((await api.get<Strategy>('/strategies/1')).source).toBe('b');
  });

  it('지운 전략은 목록에 없고, 다시 읽으면 404 다', async () => {
    await make('전략');
    await api.del('/strategies/1');
    expect(await list()).toEqual([]);
    expect(((await api.get('/strategies/1').catch((e: unknown) => e)) as ApiError).status).toBe(404);
  });

  it('예제는 언어 팀이 저장소에 써 둔 전략이다. 시험용 expected 폴더는 빼고, 권하는 것부터 놓는다', async () => {
    const examples = await api.get<StrategyExample[]>('/strategies/examples');
    expect(examples.length).toBeGreaterThanOrEqual(11);
    expect(examples[0]).toMatchObject({ name: '평균을 넘으면 알림' });
    expect(examples[0]!.source).toContain('signal above_avg_close');
    expect(examples.find((e) => e.name === '기준 종목의 공급사')!.source).toContain('contains_stock(leader.suppliers, stock)');
    expect(examples.every((e) => e.name && e.source.includes('on '))).toBe(true);
    expect(examples.some((e) => e.source.includes('102원'))).toBe(false); // expected 폴더에만 있는 코드
  });

  it('이름을 정해 두지 않은 파일은 파일 이름으로 뒤에 붙는다', () => {
    const made = examplesFrom({ '../x/examples/new/thing.alc': 'on candle(1m) {}', '../x/examples/first_signal.alc': 'a' });
    expect(made.map((e) => e.name)).toEqual(['평균을 넘으면 알림', 'new/thing']);
  });
});

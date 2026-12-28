import { expect, it, vi } from 'vitest';
import { timeframeOf } from './timeframe';

it('전략의 봉에 맞는 차트를 고르고, 없는 길이면 더 짧은 봉을 쓴다', () => {
  expect([1, 2, 5, 7, 60, 120].map(timeframeOf)).toEqual(['1m', '1m', '5m', '5m', '60m', '60m']);
});

it('분을 처음 누르면 5분봉이고, 그 뒤로는 이 브라우저에서 마지막으로 고른 분봉이다', async () => {
  const disk = new Map<string, string>();
  vi.stubGlobal('localStorage', { getItem: (k: string) => disk.get(k) ?? null, setItem: (k: string, v: string) => void disk.set(k, v) });
  const visit = async () => {
    vi.resetModules();
    return (await import('./timeframe')).lastMinutes;
  };
  expect((await visit()).get()).toBe('5m');
  (await visit()).set('120m');
  expect((await visit()).get()).toBe('120m');
  for (const old of ['"1d"', '"2m"', 'null']) {
    disk.set('stock-studio.minutes', old);
    expect((await visit()).get()).toBe('5m');
  }
});

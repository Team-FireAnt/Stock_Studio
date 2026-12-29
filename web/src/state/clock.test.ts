import { afterEach, beforeEach, expect, test, vi } from 'vitest';

const START = 1_798_072_200; // 2026-12-24 09:30:00 KST

beforeEach(() => {
  vi.resetModules(); // 앞 시험이 맞춰 둔 시계를 물려받지 않는다
  vi.useFakeTimers({ now: START * 1_000 });
});
afterEach(() => vi.useRealTimers());

test('서버가 알려 주기 전에는 이 컴퓨터의 시각을 쓴다', async () => {
  const { serverNow } = await import('./clock');
  expect(serverNow()).toBe(START);
});

test('서버의 시계가 몇 시간 달라도 따라가고, 그 뒤로는 스스로 흐른다', async () => {
  const { serverNow, syncClock } = await import('./clock');
  syncClock(START - 21_892);
  expect(serverNow()).toBe(START - 21_892);
  vi.advanceTimersByTime(3_000);
  expect(serverNow()).toBe(START - 21_892 + 3);
});

test('초 단위로 잘려 생기는 1초 안쪽의 차이로는 시계를 되돌리지 않는다', async () => {
  const { serverNow, syncClock } = await import('./clock');
  vi.advanceTimersByTime(900);
  syncClock(START); // 서버는 0.9초를 버리고 보낸다
  expect(serverNow()).toBeCloseTo(START + 0.9, 3);
});

test('이을 때 서버가 다시 준 몇 초 전의 시각으로는 시계를 되돌리지 않는다', async () => {
  const { serverNow, syncClock } = await import('./clock');
  syncClock(START - 21_892);
  vi.advanceTimersByTime(300);
  syncClock(START - 21_896); // 채널에 남아 있던 4초 전 값
  expect(serverNow()).toBeCloseTo(START - 21_892 + 0.3, 3);
  vi.advanceTimersByTime(5_000);
  syncClock(START - 21_887);
  expect(serverNow()).toBeCloseTo(START - 21_892 + 5.3, 3);
});

test('이 컴퓨터의 시계가 정말 앞으로 당겨졌으면 몇 번 안에 서버의 시각으로 돌아온다', async () => {
  const { serverNow, syncClock } = await import('./clock');
  syncClock(START);
  vi.setSystemTime((START + 60) * 1_000); // 실제로는 0초가 지났다
  for (let i = 0; i < 3; i++) syncClock(START);
  expect(serverNow()).toBe(START);
});

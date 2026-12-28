import { afterEach, expect, it, vi } from 'vitest';
import { ApiError, api, isUnlinked, UNLINKED } from './client';

vi.mock('./live', () => ({ onReconnect: () => () => {} }));
afterEach(() => vi.unstubAllGlobals());

it('받을 곳이 없는 값은 보내지 않고 "아직 연결되지 않았어요"로 답한다', async () => {
  const fetched = vi.fn();
  vi.stubGlobal('fetch', fetched);
  for (const ask of [api.get('/strategies'), api.post('/orders', {}), api.put('/watchlist'), api.del('/orders/1')]) {
    const error: unknown = await ask.catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).message).toBe(UNLINKED);
    expect(isUnlinked(error)).toBe(true);
  }
  expect(fetched).not.toHaveBeenCalled();
});

it('다른 오류는 받을 곳이 없는 것으로 보지 않는다', () => {
  expect(isUnlinked(new ApiError('시세를 읽지 못했어요.', 502))).toBe(false);
  expect(isUnlinked(null)).toBe(false);
});

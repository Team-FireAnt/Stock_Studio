import { createElement } from 'react';
import { prerender } from 'react-dom/static';
import { beforeEach, expect, it, vi } from 'vitest';
import { FileError, forgetFailures, lazyFile } from './lazyFile';

const file = { default: ({ name }: { name: string }) => createElement('p', null, `${name} 화면`) };
let online: boolean;
const load = vi.fn(() => (online ? Promise.resolve(file) : Promise.reject(new Error('Failed to fetch'))));

/** 그린 글. 그리지 못했으면 오류 */
async function draw(Part: ReturnType<typeof lazyFile<{ name: string }>>) {
  try {
    const { prelude } = await prerender(createElement(Part, { name: '홈' }), { onError: () => {} });
    return await new Response(prelude).text();
  } catch (e) {
    return e;
  }
}
beforeEach(() => {
  load.mockClear();
  forgetFailures();
});

it('받은 파일은 다시 받지 않는다', async () => {
  online = true;
  const Part = lazyFile(load);
  expect(await draw(Part)).toContain('홈 화면');
  expect(await draw(Part)).toContain('홈 화면');
  expect(load).toHaveBeenCalledTimes(1);
});

it('받지 못했으면 그렇다고 알리고, 잊은 뒤에는 다시 받아서 연다', async () => {
  online = false;
  const Part = lazyFile(load);
  const error = await draw(Part);
  expect(error).toBeInstanceOf(FileError);
  expect((error as Error).message).toBe('Failed to fetch');

  online = true;
  forgetFailures();
  expect(await draw(Part)).toContain('홈 화면');
});

it('받지 못한 것을 알리기 전에는 혼자 거듭 받지 않는다', async () => {
  online = false;
  const Part = lazyFile(load);
  await draw(Part);
  await draw(Part);
  expect(load).toHaveBeenCalledTimes(1);
});

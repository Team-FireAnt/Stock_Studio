import { beforeEach, expect, it, vi } from 'vitest';
import { api } from '../../../api/client';
import { draftOf, dropDraft, send, write } from './drafts';

const PATH = '/community/000660';
/** 끝낼 때를 시험에서 정하는 약속 */
function later() {
  let resolve = () => {}, reject = (_: Error) => {};
  const promise = new Promise<void>((yes, no) => ([resolve, reject] = [yes, no]));
  return { promise, resolve, reject };
}
function slowPost() {
  const answer = later();
  const post = vi.spyOn(api, 'post').mockReturnValue(answer.promise);
  return { post, answer };
}

beforeEach(() => {
  vi.restoreAllMocks();
  dropDraft(PATH);
});

it('보내는 중인 것은 칸이 아니라 주소에 남아서, 칸을 닫았다 열어도 두 번 보내지 않는다', async () => {
  const { post, answer } = slowPost();
  write(PATH, '느린 등록');
  const first = send(PATH);
  expect(draftOf(PATH)).toEqual({ text: '느린 등록', sending: true });
  expect(await send(PATH)).toBe(false);
  answer.resolve();
  expect(await first).toBe(true);
  expect(post).toHaveBeenCalledTimes(1);
  expect(draftOf(PATH)).toEqual({ text: '' });
});

it('올리지 못하면 쓴 글과 까닭을 남기고, 고치기 시작하면 까닭을 거둔다', async () => {
  const { answer } = slowPost();
  write(PATH, '안 되는 글');
  answer.reject(new Error('저장하지 못했어요.'));
  expect(await send(PATH)).toBe(false);
  expect(draftOf(PATH)).toEqual({ text: '안 되는 글', failed: '저장하지 못했어요.' });
  write(PATH, '안 되는 글!');
  expect(draftOf(PATH)).toEqual({ text: '안 되는 글!' });
});

it('먼저 할 일이 끝난 다음에 보낸다', async () => {
  const { post, answer } = slowPost();
  answer.resolve();
  const ready = later();
  write(PATH, '목록보다 빠른 글');
  const sent = send(PATH, () => ready.promise);
  await Promise.resolve();
  expect(post).not.toHaveBeenCalled();
  ready.resolve();
  expect(await sent).toBe(true);
  expect(post).toHaveBeenCalledTimes(1);
});

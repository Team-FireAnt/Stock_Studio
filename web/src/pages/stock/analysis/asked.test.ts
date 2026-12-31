import { afterEach, expect, it, vi } from 'vitest';
import type { AskReply } from '../../../api/types';
import { ask, clearTalk, isWaiting, talkOf } from './asked';

// 받을 곳이 아직 없는 요청이라, 가짜 fetch 로 보내 답을 다루는 로직만 시험한다
vi.mock('../../../api/client', async (real) => (await import('../../../api/testFetch')).withFetch(await real()));

const reply: AskReply = { blocks: [], provider: 'rules', note: '' };
const answers: { ok: (body: unknown, status?: number) => void }[] = [];
vi.stubGlobal('fetch', () => new Promise<Response>((resolve) => {
  answers.push({ ok: (body, status = 200) => resolve(new Response(JSON.stringify(body), { status })) });
}));
afterEach(() => {
  clearTalk('000660');
  answers.length = 0;
});

it('답을 기다리는 동안에는 한 번만 묻는다', async () => {
  const first = ask('000660', '왜?');
  await ask('000660', '또?');
  expect(answers).toHaveLength(1);
  expect(isWaiting(talkOf('000660').get())).toBe(true);
  answers[0]!.ok(reply);
  await first;
  expect(talkOf('000660').get()).toEqual([{ question: '왜?', reply }]);
});

it('실패한 물음을 다시 보내면 그 자리에 답이 온다', async () => {
  const failed = ask('000660', '왜?');
  answers[0]!.ok({ detail: '잠시 뒤에 물어봐 주세요.' }, 503);
  await failed;
  expect(talkOf('000660').get()).toEqual([{ question: '왜?', error: '잠시 뒤에 물어봐 주세요.' }]);
  const again = ask('000660', '왜?');
  answers[1]!.ok(reply);
  await again;
  expect(talkOf('000660').get()).toEqual([{ question: '왜?', reply }]);
});

it('답을 기다리는 동안 대화를 지우면 늦게 온 답은 버린다', async () => {
  const late = ask('000660', '왜?');
  clearTalk('000660');
  answers[0]!.ok(reply);
  await late;
  expect(talkOf('000660').get()).toEqual([]);
});
